"""A89.4: ``spec pack`` — the change between branches, one test per scenario of the spec's R10 and R11.

The scenarios are in ``docs/specs/work-orchestration/spec-notation.spec.md``. Each test builds a small git
repository in a temporary folder — a target branch ``main`` and a job branch ``_aitna/A9-demo.1`` — and packs the
athlos ``A9.1`` against it.
"""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

from common import findings as findings_module

_AKMON = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location("spec_tool", _AKMON / "tools" / "spec.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # a dataclass resolves its module by name
    spec.loader.exec_module(module)
    return module


spec_tool = _load()
TEXTS = spec_tool.spec_texts()

JOB = "_aitna/A9-demo.1"
TEST_FILE = "tests/test_x.py"
SPEC_FILE = "docs/specs/x.spec.md"
DELTA_FILE = "docs/specs/x.A9.1.delta.spec.md"
TEST_BODY = "def test_a():\n    pass\n"

_HEADER = "# Specification — pack\n\n> **Stage: accepted.** Design: none.\n\n"
_TABLE = "\n| Athlos | Requirements |\n|---|---|\n| A9.1 the athlos | {numbers} |\n"


def _requirement(number: int, marker: str, sentence: str = "The check SHALL do it") -> str:
    tail = f" · {marker}" if marker else ""
    return (
        f"### R{number}-rule-{number} — Rule {number}{tail} · A9.1\n\n{sentence}.\n\n"
        f"- **R{number}.1 — case.** GIVEN a · WHEN b · THEN c. Test: `unit {TEST_FILE}::test_a`.\n\n"
    )


def _spec(*blocks: str, numbers: str = "R1") -> str:
    return _HEADER + "".join(blocks) + _TABLE.format(numbers=numbers)


def _delta(*blocks: str) -> str:
    return "# Delta — pack\n\n> **Stage: accepted.** Delta of: [x](x.spec.md).\n\n" + "".join(blocks)


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return done.stdout.strip()


def _commit(root: Path, message: str, files: dict[str, str | None]) -> None:
    """Write ``files`` (``None`` deletes one) and commit them all with ``message``."""
    for name, text in files.items():
        path = root / name
        if text is None:
            path.unlink()
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", message)


@pytest.fixture(autouse=True)
def _isolated_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for variable in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))


def _repo(root: Path, base_spec: str) -> Path:
    """A repository whose ``main`` holds ``base_spec``, with the job branch checked out from it."""
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _commit(root, "base", {"_aitna/.akmon.toml": "", SPEC_FILE: base_spec, TEST_FILE: TEST_BODY})
    _git(root, "checkout", "-q", "-b", JOB)
    return root


def _pack(root: Path):
    return spec_tool.pack(root, TEXTS, "A9.1", "main")


def _rules(packed) -> list[str]:
    return [item.code for item in packed.findings]


LANDED_BASE = _spec(_requirement(1, ""))


def _landed_branch(root: Path, *, ground: str = "ADDED (D-X (a))") -> None:
    """The job branch: a delta adding R2, then the commit that lands it into the specification."""
    _commit(root, "A9.1: work", {DELTA_FILE: _delta(_requirement(2, ground))})
    landed = _spec(_requirement(1, ""), _requirement(2, "ground D-X (a)"), numbers="R1, R2")
    _commit(root, "A9.1: land x", {SPEC_FILE: landed, DELTA_FILE: None})


# R10 ---------------------------------------------------------------------------------------


def test_unlanded_athlos_refused(tmp_path: Path) -> None:
    root = _repo(tmp_path / "r", LANDED_BASE)
    _commit(root, "A9.1: work", {SPEC_FILE: _spec(_requirement(1, ""), _requirement(4, "ADDED (D-X (a))"))})
    packed = _pack(root)
    [finding] = [item for item in packed.findings if item.code == "spec.pack-unlanded"]
    assert "R4" in finding.message
    assert "spec land A9.1" in finding.fix
    assert findings_module.exit_code(list(packed.findings)) == 1
    _commit(root, "A9.1: delta", {DELTA_FILE: _delta(_requirement(5, "ADDED"))})
    left = [item for item in _pack(root).findings if item.code == "spec.pack-delta-left"]
    assert [item.target for item in left] == [DELTA_FILE]


def test_change_after_landing_fixed_forward(tmp_path: Path) -> None:
    root = _repo(tmp_path / "r", LANDED_BASE)
    _landed_branch(root)
    assert [item for item in _pack(root).findings if item.severity == "error"] == []
    _commit(root, "fix the test", {TEST_FILE: TEST_BODY + "\n\ndef test_extra():\n    pass\n"})
    [finding] = [item for item in _pack(root).findings if item.code == "spec.pack-contract-after"]
    assert TEST_FILE in finding.message
    assert "MODIFIED" in finding.fix and "spec land A9.1" in finding.fix
    for word in ("reset", "rebase", "amend"):
        assert word not in (finding.message + finding.fix).lower(), word


def test_ordinary_commits_after_landing_pass(tmp_path: Path) -> None:
    root = _repo(tmp_path / "r", LANDED_BASE)
    _landed_branch(root)
    _git(root, "checkout", "-q", "main")
    _commit(root, "the target moves", {"docs/other.md": "other\n"})
    _git(root, "checkout", "-q", JOB)
    _git(root, "merge", "-q", "--no-ff", "-m", "merge main", "main")
    _commit(root, "ordinary", {"README.md": "readme\n"})
    packed = _pack(root)
    assert [item for item in packed.findings if item.severity == "error"] == []
    assert spec_tool.main(["pack", "A9.1", "--root", str(root), "--target", "main"]) == 0


# R11 ---------------------------------------------------------------------------------------


def test_stale_target_named(tmp_path: Path) -> None:
    root = _repo(tmp_path / "r", LANDED_BASE)
    _landed_branch(root)
    _git(root, "checkout", "-q", "main")
    _commit(root, "the target moves", {"docs/other.md": "other\n"})
    _git(root, "checkout", "-q", JOB)
    [finding] = [item for item in _pack(root).findings if item.code == "spec.pack-target-stale"]
    assert "main" in finding.message and "merge" in finding.fix


_SECTION = re.compile(r"^=== (\S+) \[(merge base|as reviewed|head)[^\]]*\] ===$")


def _sections(lines: tuple[str, ...]) -> dict[tuple[str, str], str]:
    """The carried texts of a pack by ``(path, merge base | as reviewed | head)``."""
    found: dict[tuple[str, str], list[str]] = {}
    key = None
    for line in lines:
        if match := _SECTION.match(line):
            key = (match.group(1), match.group(2))
            found[key] = []
        elif key is not None:
            found[key].append(line)
    return {name: "\n".join(text) for name, text in found.items()}


def test_three_texts(tmp_path: Path) -> None:
    root = _repo(tmp_path / "r", LANDED_BASE)
    _landed_branch(root)
    texts = _sections(_pack(root).lines)
    assert "R2" not in texts[SPEC_FILE, "merge base"], "the merge base holds no R2"
    assert "(absent)" in texts[DELTA_FILE, "merge base"]
    assert "R2" not in texts[SPEC_FILE, "as reviewed"], "the specification as reviewed holds the delta apart"
    assert "Delta of: [x](x.spec.md)" in texts[DELTA_FILE, "as reviewed"], "the delta as reviewed is carried"
    assert "ground D-X (a)" in texts[SPEC_FILE, "head"], "the head holds the landed specification"
    assert "(absent)" in texts[DELTA_FILE, "head"], "the delta is gone at the head"


def test_findings_against_target(tmp_path: Path) -> None:
    root = _repo(tmp_path / "r", _spec(_requirement(1, ""), _requirement(2, "", "The check SHALL do two")))
    _commit(
        root,
        "A9.1: work",
        {
            DELTA_FILE: _delta(
                _requirement(2, "MODIFIED (The check SHALL do two)", "The check SHALL do twice"),
                _requirement(7, "ADDED (D-X (a))"),
            )
        },
    )
    landed = _spec(
        _requirement(1, ""),
        _requirement(2, "", "The check SHALL do twice"),
        _requirement(7, "ground D-X (a)"),
        numbers="R1, R2, R7",
    )
    _commit(root, "A9.1: land x", {SPEC_FILE: landed, DELTA_FILE: None})
    _git(root, "checkout", "-q", "main")
    moved = _spec(
        _requirement(1, ""),
        _requirement(2, "", "The check SHALL do many"),
        _requirement(7, "", "The target holds R7"),
        numbers="R1, R2, R7",
    )
    _commit(root, "the target moves", {SPEC_FILE: moved})
    _git(root, "checkout", "-q", JOB)
    found = {item.code: item for item in _pack(root).findings}
    assert "R2" in found["spec.pack-quote-moved"].message
    assert "R7" in found["spec.pack-number-held"].message
    assert "R8" in found["spec.pack-number-held"].fix, "it names the next free number"


# the target branch (D-A89-4-TARGET): --target, the record's key, the remote's HEAD, the local fallback ------


def _two_moved_targets(root: Path) -> None:
    """``main`` and ``develop`` each hold a commit the checked-out job branch lacks, so a pack names its target."""
    _git(root, "checkout", "-q", "main")
    _commit(root, "main moves", {"docs/main.md": "main\n"})
    _git(root, "checkout", "-q", "-b", "develop", "main~1")
    _commit(root, "develop moves", {"docs/develop.md": "develop\n"})
    _git(root, "checkout", "-q", JOB)


def _origin(root: Path, *, head: str) -> Path:
    """A bare repository beside ``root`` as ``origin`` (a file remote, no network), whose HEAD is ``head``."""
    bare = root.parent / "origin.git"
    _git(root.parent, "init", "-q", "--bare", str(bare))
    _git(root, "remote", "add", "origin", str(bare))
    _git(root, "push", "-q", "origin", "main", "develop")
    _git(bare, "symbolic-ref", "HEAD", f"refs/heads/{head}")
    return bare


def _targeted(root: Path, capsys: pytest.CaptureFixture[str], *options: str) -> tuple[int, str, str]:
    """``spec pack A9.1`` with ``options``: its exit status, and what it printed on stdout and stderr."""
    code = spec_tool.main(["pack", "A9.1", "--root", str(root), *options])
    out, err = capsys.readouterr()
    return code, out, err


def _stale_target(output: str) -> str:
    """The branch the ``pack-target-stale`` finding names."""
    [line] = [line for line in output.splitlines() if "spec.pack-target-stale" in line]
    return re.search(r"target branch (\S+) is not", line).group(1)


def _record(root: Path, text: str) -> None:
    (root / "_aitna" / ".akmon.toml").write_text(text, encoding="utf-8")


def test_target_option_wins(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _repo(tmp_path / "r", LANDED_BASE)
    _two_moved_targets(root)
    _origin(root, head="main")
    _record(root, '[git]\ndefault_branch = "main"\n')
    _, out, _ = _targeted(root, capsys, "--target", "develop")
    assert _stale_target(out) == "develop"


def test_target_key_wins_over_the_remote(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _repo(tmp_path / "r", LANDED_BASE)
    _two_moved_targets(root)
    _origin(root, head="main")
    _record(root, '[git]\ndefault_branch = "develop"\n')
    _, out, _ = _targeted(root, capsys)
    assert _stale_target(out) == "develop"


def test_target_is_the_remotes_head(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _repo(tmp_path / "r", LANDED_BASE)
    _two_moved_targets(root)
    _origin(root, head="develop")
    _, out, _ = _targeted(root, capsys)
    assert _stale_target(out) == "develop"


def test_target_falls_back_to_the_local_origin_head(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _repo(tmp_path / "r", LANDED_BASE)
    _two_moved_targets(root)
    _origin(root, head="main")
    _git(root, "remote", "set-head", "origin", "develop")
    _git(root, "remote", "set-url", "origin", str(tmp_path / "gone.git"))  # unreachable: the lookup fails
    _, out, _ = _targeted(root, capsys)
    assert _stale_target(out) == "develop"


@pytest.mark.parametrize(
    ("names", "expected"),
    [(("develop", "main"), "develop"), (("main",), "main"), (("master",), "master")],
)
def test_target_falls_back_to_the_first_local_default(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], names: tuple[str, ...], expected: str
) -> None:
    """No remote at all: the first of ``develop``, ``main``, ``master`` that exists here."""
    root = _repo(tmp_path / "r", LANDED_BASE)
    _git(root, "branch", "-m", "main", "trunk")
    for name in names:
        _git(root, "branch", name, "trunk")
        _git(root, "checkout", "-q", name)
        _commit(root, f"{name} moves", {f"docs/{name}.md": "x\n"})
    _git(root, "checkout", "-q", JOB)
    _, out, _ = _targeted(root, capsys)
    assert _stale_target(out) == expected


def test_no_target_names_its_fix(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _repo(tmp_path / "r", LANDED_BASE)
    _git(root, "branch", "-m", "main", "trunk")
    code, out, _ = _targeted(root, capsys)
    assert code == 2
    assert "[git] default_branch" in out and "--target" in out


def test_target_key_is_read_strictly(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _repo(tmp_path / "r", LANDED_BASE)
    _record(root, "[git]\ndefault_branch = 3\n")
    code, out, _ = _targeted(root, capsys)
    assert code == 2
    assert "default_branch" in out


def test_branch_edit_of_a_held_requirement_is_no_new_number(tmp_path: Path) -> None:
    """A89.5: a branch that rewrites the heading of an ``ADDED`` requirement the merge base and the target hold
    alike (naming it, R15.7) adds no number: only a number the target holds differently is ``pack-number-held``.
    """
    unnamed = _requirement(1, "ADDED (D-X (a))").replace("### R1-rule-1 —", "### R1 —")
    root = _repo(tmp_path / "r", _spec(unnamed))
    _commit(root, "A9.1: work", {SPEC_FILE: _spec(_requirement(1, "ADDED (D-X (a))"))})
    _commit(root, "A9.1: land x", {SPEC_FILE: _spec(_requirement(1, "ground D-X (a)"))})
    assert "spec.pack-number-held" not in _rules(_pack(root))
    _git(root, "checkout", "-q", "main")
    _commit(root, "the target moves R1", {SPEC_FILE: _spec(unnamed.replace("SHALL do it", "SHALL do more"))})
    _git(root, "checkout", "-q", JOB)
    assert "spec.pack-number-held" in _rules(_pack(root)), "a number the target changed since the base still clashes"
