"""A89.6: ``tools/spec.py`` — ``spec verify``, one test per scenario of the delta's R16.

The scenarios are in ``docs/specs/work-orchestration/spec-notation.A89.6.delta.spec.md``. Each test builds a
small project in a temporary folder — an ``_aitna`` layout with a record whose ``[test].runner`` is a real small
runner, a ``python3`` script that exits 0 or 1 by the test id it is given — and runs ``verify`` on it, beside
tests for the points of the brief the three scenarios do not cover.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shlex
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

_AKMON = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location("spec_tool_verify", _AKMON / "tools" / "spec.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # a dataclass resolves its module by name
    spec.loader.exec_module(module)
    return module


spec_tool = _load()
TEXTS = spec_tool.spec_texts()

RECORD = "_aitna/.akmon.toml"
MEASUREMENTS = "_aitna/MEASUREMENTS.md"
TEST_FILE = "tests/test_x.py"
# the runner: a ``python3`` script that exits 0 for a target ending ``test_a``, 1 for any other, printing a few
# lines; ``runner`` in the record names it by its absolute path.
RUNNER_SCRIPT = """import sys
target = sys.argv[1] if len(sys.argv) > 1 else ""
print("running", target)
print("a detail line")
sys.exit(0 if target.endswith("test_a") else 1)
"""


class FakeRunner:
    """Counts what was handed to the runner and answers alike; nothing of the project runs."""

    def __init__(self, returncode: int = 0) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.returncode = returncode

    def __call__(self, argv, cwd, timeout):
        self.calls.append(tuple(argv))
        return subprocess.CompletedProcess(list(argv), self.returncode, stdout="out line", stderr="")


def _spec_text(body: str) -> str:
    head = "# Specification — a test\n\n> **Stage: accepted.** Design: none.\n\n"
    table = "\n| Athlos | Requirements |\n|---|---|\n| A9.1 the athlos | R1 |\n"
    return head + body + table


def _plan_text() -> str:
    front = "---\nid: A9\nname: demo\ntitle: demo\ntasks: A9\n---\n# Plan\n\n## Athlos\n\n"
    return front + "- A9.1 · the athlos · tasks A9 · result: done\n"


def _athlos_text(steps: tuple[str, ...]) -> str:
    return "---\nid: A9\nname: demo\nnext: x\n---\n\n## Steps\n\n" + "\n".join(steps) + "\n"


def _write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _project(
    root: Path, body: str, steps: tuple[str, ...], runner: str | None = "default", files: dict[str, str] | None = None
) -> Path:
    """A project with the ergon ``A9-demo`` and a record whose ``[test].runner`` is the real runner script.

    ``runner`` is the record's value as written (``None`` for no ``runner`` key); ``"default"`` names the
    ``python3`` script beside the project root. ``files`` may overwrite the record (``RECORD``) and add files.
    """
    _write(root, RECORD, "")
    _write(root, "docs/specs/a.spec.md", _spec_text(body))
    ergon = "_aitna/.ergon/A9-demo"
    _write(root, f"{ergon}/PLAN.md", _plan_text())
    _write(root, f"{ergon}/1/ATHLOS.md", _athlos_text(steps))
    record = "[test]\n"
    if runner == "default":
        _write(root, "runner.py", RUNNER_SCRIPT)
        record += f'runner = "python3 {(root / "runner.py").as_posix()}"\n'
    elif runner is not None:
        record += f"runner = {runner}\n"
    _write(root, RECORD, record)
    for name, text in (files or {}).items():
        _write(root, name, text)
    return root


def _states(root: Path, run=None) -> list:
    return spec_tool.verify(root, TEXTS, "A9.1", **({"run": run} if run is not None else {}))


def _lines(root: Path, run=None) -> list[str]:
    states = _states(root, run)
    return spec_tool.verify_lines(states, "A9.1", TEXTS, "A9.1-demo — the demo")


def _exit(root: Path) -> int:
    return spec_tool.main(["verify", "A9.1", "--root", str(root)])


PASS_BODY = """### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The tool SHALL run.

- **R1.1 — pass.** Test: `unit tests/test_x.py::test_a`.
"""
BOTH_BODY = """### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The tool SHALL run.

- **R1.1 — pass.** Test: `unit tests/test_x.py::test_a`.
- **R1.2 — fail.** Test: `unit tests/test_x.py::test_b`.
"""
TWO_TESTS = "def test_a():\n    pass\n\n\ndef test_b():\n    pass\n"


# R16.1 ------------------------------------------------------------------------------------


def test_verify_runs_each_scenario(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    root = _project(tmp_path, body=BOTH_BODY, steps=("- [x] R1.1", "- [x] R1.2"), files={TEST_FILE: TWO_TESTS})
    states = _states(root)
    assert [item.state for item in states] == ["pass", "fail"]
    lines = _lines(root)
    assert lines[0] == "A9.1-demo — the demo"
    assert "R1-rule-1 — One" in lines
    assert lines[-1] == "A9.1: 1 pass, 1 fail, 0 missing, 0 open, 0 not run"
    failed = [line for line in lines if line.startswith("R1.2:")]
    assert failed[0].endswith("fail")
    after = lines[lines.index(failed[0]) + 1 :]
    assert after[0].startswith("    python3 ")
    assert "tests/test_x.py::test_b" in after[0]
    assert "    running tests/test_x.py::test_b" in after[1:]
    assert _exit(root) == 1


# R16.2 ------------------------------------------------------------------------------------


def test_verify_names_what_is_not_run(tmp_path: Path) -> None:
    body = """### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The tool SHALL run.

- **R1.3 — unbuilt.** Test: `unit tests/test_x.py::test_gone`.
- **R1.4 — measured.** Test: `live M1`.
- **R1.5 — corpus.** Test: `conf conformance/c.toml`.
"""
    files = {
        TEST_FILE: "def test_a():\n    pass\n",
        MEASUREMENTS: "- M1 · a probe on a named version · 2026-09 · probe\n",
        "conformance/c.toml": "id = 1\n",
    }
    root = _project(
        tmp_path, body=body, steps=("- [ ] R1.3", "- [ ] R1.4", "- [ ] R1.5", "- [ ] write the README"), files=files
    )
    runner = FakeRunner()
    states = _states(root, runner)
    assert [item.state for item in states] == ["open", "not run", "not run", "not run"]
    assert states[1].reason == "measured M1"
    assert states[2].reason == "the conformance corpus runs it"
    assert states[3].reason == "the step names no scenario"
    assert runner.calls == []  # nothing is handed to the runner for them
    assert _exit(root) == 0


# R16.3 ------------------------------------------------------------------------------------


def test_verify_fails_without_test_or_runner(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    # a checked step whose test is missing: missing with the check's reason, exit 1
    body = """### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The tool SHALL run.

- **R1.1 — gone.** Test: `unit tests/test_x.py::test_gone`.
"""
    missing = _project(tmp_path / "a", body=body, steps=("- [x] R1.1",), runner=None, files={TEST_FILE: TWO_TESTS})
    [state] = _states(missing)
    assert state.state == "missing"
    assert "test_gone" in state.reason
    assert _exit(missing) == 1
    # a runner that cannot start: fail naming the program, exit 1
    nowhere = _project(
        tmp_path / "b",
        body=PASS_BODY,
        steps=("- [x] R1.1",),
        runner='"no-such-program-xyz"',
        files={TEST_FILE: TWO_TESTS},
    )
    [state] = _states(nowhere)
    assert state.state == "fail"
    assert "no-such-program-xyz" in state.reason
    assert _exit(nowhere) == 1
    # no runner at all: exit 2, the fix naming the key and the record
    empty = _project(tmp_path / "c", body=PASS_BODY, steps=("- [x] R1.1",), runner=None, files={TEST_FILE: TWO_TESTS})
    assert _exit(empty) == 2
    said = capsys.readouterr().out
    assert "[test].runner" in said
    assert RECORD in said


# the points of the brief the three scenarios do not cover --------------------------------


def test_verify_timeout(tmp_path: Path) -> None:
    def hangs(argv, cwd, timeout):
        raise subprocess.TimeoutExpired(cmd=list(argv), timeout=timeout)

    root = _project(tmp_path, body=PASS_BODY, steps=("- [x] R1.1",), files={TEST_FILE: TWO_TESTS})
    [state] = _states(root, hangs)
    assert state.state == "fail"
    assert "timed out" in state.reason


def test_verify_program_not_found(tmp_path: Path) -> None:
    def missing(argv, cwd, timeout):
        raise OSError(2, "no such file or directory")

    root = _project(tmp_path, body=PASS_BODY, steps=("- [x] R1.1",), files={TEST_FILE: TWO_TESTS})
    [state] = _states(root, missing)
    assert state.state == "fail"
    assert "python3" in state.reason  # the program, argv[0], is named
    assert "ENOENT" in state.reason  # the symbolic errno, not the message


def test_verify_unchecked_failure_reported_not_fatal(tmp_path: Path) -> None:
    body = """### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The tool SHALL run.

- **R1.2 — fail.** Test: `unit tests/test_x.py::test_b`.
"""
    root = _project(tmp_path, body=body, steps=("- [ ] R1.2",), files={TEST_FILE: TWO_TESTS})
    [state] = _states(root)
    assert state.state == "fail"  # an unbuilt scenario may fail: test first
    assert _exit(root) == 0


def test_verify_argv_order(tmp_path: Path) -> None:
    body = """### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The tool SHALL run.

- **R1.1 — two.** Test: `unit tests/test_x.py::test_b`; `unit tests/test_y.py::test_a`.
"""
    root = _project(
        tmp_path,
        body=body,
        steps=("- [x] R1.1",),
        files={TEST_FILE: TWO_TESTS, "tests/test_y.py": TWO_TESTS},
    )
    runner = FakeRunner()
    _states(root, runner)
    assert runner.calls[0][-2:] == ("tests/test_x.py::test_b", "tests/test_y.py::test_a")


def test_verify_bare_reference_joined_with_test_root(tmp_path: Path) -> None:
    body = """### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The tool SHALL run.

- **R1.1 — bare.** Test: `unit test_x.py::test_a`.
"""
    root = _project(
        tmp_path,
        body=body,
        steps=("- [x] R1.1",),
        runner=None,
        files={
            RECORD: '[test]\nroot = "tests"\nrunner = "python3 fake-runner"\n',
            TEST_FILE: TWO_TESTS,
        },
    )
    runner = FakeRunner()
    _states(root, runner)
    assert runner.calls[0][-1] == "tests/test_x.py::test_a"


def test_verify_step_naming_two_specifications(tmp_path: Path) -> None:
    body = """### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The tool SHALL run.

- **R1.1 — pass.** Test: `unit tests/test_x.py::test_a`.
"""
    root = _project(
        tmp_path,
        body=body,
        steps=("- [x] R1.1",),
        files={TEST_FILE: TWO_TESTS, "docs/specs/b.spec.md": _spec_text(body)},
    )
    runner = FakeRunner()
    [state] = _states(root, runner)
    assert state.state == "not run"
    assert "several specifications" in state.reason
    assert runner.calls == []


def test_verify_runner_value_checked(tmp_path: Path) -> None:
    # an empty runner names the key; a value that is not a string is the record error, as [test] root is
    empty = _project(tmp_path / "a", body=PASS_BODY, steps=("- [x] R1.1",), runner='""', files={TEST_FILE: TWO_TESTS})
    assert _exit(empty) == 2
    wrong = _project(tmp_path / "b", body=PASS_BODY, steps=("- [x] R1.1",), runner="5", files={TEST_FILE: TWO_TESTS})
    assert _exit(wrong) == 2


def test_verify_runner_unparsable(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    # a runner shlex.split refuses: the error names the key, the record's path, the value and the reason
    root = _project(
        tmp_path, body=PASS_BODY, steps=("- [x] R1.1",), runner='"python3 \'x"', files={TEST_FILE: TWO_TESTS}
    )
    assert _exit(root) == 2
    said = capsys.readouterr().out
    assert "[test].runner" in said
    assert RECORD in said
    assert "python3 'x" in said  # the value as written
    assert "quotation" in said  # the reason


def test_verify_spaces_only_runner(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    # a runner that splits to no words is no runner: the same error as no runner at all
    root = _project(tmp_path, body=PASS_BODY, steps=("- [x] R1.1",), runner='"   "', files={TEST_FILE: TWO_TESTS})
    assert _exit(root) == 2
    said = capsys.readouterr().out
    assert "[test].runner" in said


def test_verify_killed_by_signal(tmp_path: Path) -> None:
    # a runner killed by a signal: fail with a reason naming the signal, not a bare fail
    root = _project(
        tmp_path,
        body=PASS_BODY,
        steps=("- [x] R1.1",),
        runner="\"sh -c 'kill -9 $$'\"",
        files={TEST_FILE: TWO_TESTS},
    )
    [state] = _states(root)
    assert state.state == "fail"
    assert state.reason == "killed by signal 9"
    assert _exit(root) == 1


# a run stops everything it started (remark 1 on call-63d207755a) ---------------------------


def _gone(pid: int, within: float = 5.0) -> bool:
    """Whether ``pid`` is gone (or a zombie no one reaps) within ``within`` seconds."""
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        stat = Path(f"/proc/{pid}/stat")
        if stat.is_file() and stat.read_text().split(")")[-1].split()[0] == "Z":
            return True
        time.sleep(0.05)
    return False


def _child_runner(tmp_path: Path, then: str) -> tuple[list[str], Path]:
    """A runner that starts a background child of 61.5 s, writes its pid, then does ``then``."""
    pid_file = tmp_path / "child.pid"
    script = f"sleep 61.5 & echo $! > {pid_file}; {then}"
    return ["sh", "-c", script], pid_file


@pytest.mark.skipif(sys.platform == "win32", reason="a process group is POSIX")
def test_verify_timeout_stops_the_whole_run(tmp_path: Path) -> None:
    argv, pid_file = _child_runner(tmp_path, "sleep 61.5")
    with pytest.raises(subprocess.TimeoutExpired):
        spec_tool._subprocess_run(argv, tmp_path, 1)
    assert _gone(int(pid_file.read_text())), "the child of a timed-out run lives on"


@pytest.mark.skipif(sys.platform == "win32", reason="a process group is POSIX")
def test_verify_run_leaves_no_child(tmp_path: Path) -> None:
    argv, pid_file = _child_runner(tmp_path, "echo done")
    done = spec_tool._subprocess_run(argv, tmp_path, 30)
    assert done.returncode == 0
    assert "done" in done.stdout
    assert _gone(int(pid_file.read_text())), "a background child outlives the run"


@pytest.mark.skipif(sys.platform == "win32", reason="a process group is POSIX")
def test_verify_interrupt_stops_the_whole_run(tmp_path: Path) -> None:
    argv, pid_file = _child_runner(tmp_path, "sleep 61.5")
    root = _project(
        tmp_path, PASS_BODY, ("- [x] R1.1",), json.dumps(" ".join(map(shlex.quote, argv))), {TEST_FILE: TWO_TESTS}
    )
    command = [sys.executable, str(_AKMON / "tools" / "spec.py"), "verify", "A9.1", "--root", str(root)]
    with subprocess.Popen(
        command, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    ) as process:
        deadline = time.monotonic() + 30
        while not (pid_file.is_file() and pid_file.read_text().strip()) and time.monotonic() < deadline:
            time.sleep(0.05)
        os.killpg(process.pid, signal.SIGINT)
    assert _gone(int(pid_file.read_text())), "the child of an interrupted run lives on"
