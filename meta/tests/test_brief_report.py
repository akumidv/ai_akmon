"""A86.1: ``tools/park/brief.py`` — one test per scenario of the specification's R7."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

_AKMON = Path(__file__).resolve().parents[2]
_TOOLS = _AKMON / "tools"
for _entry in (_TOOLS, _TOOLS / "park", _TOOLS / "tasks"):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

import task_check  # noqa: E402


def _load():
    spec = importlib.util.spec_from_file_location("brief_tool", _AKMON / "tools" / "park" / "brief.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # a dataclass resolves its module by name
    spec.loader.exec_module(module)
    return module


brief = _load()
TEXTS = brief._texts()

BRIEF_SECTIONS = {
    "Goal": "Build the tool.",
    "Sources": "- `docs/design/d.md@abc1234` — design\n- docs/adr/a.md § D14 — accepted",
    "Scope": "Checkpoint: meta/.ergon/A1-x/sessions/s1.md\nOwns tools/x.py.",
    "Out of scope": "The hook.",
    "Working shape": "H: it is fast · bar: 1s",
    "Decided": "- D-A a → ADR 1/D1",
    "Open": "- D-X: which format — the owner — keep the old one until answered",
    "Do": "1. Write it.\n2. Test it.",
    "Done when": "- R1.1, R1.2\n- `uv run pytest -q → exit 0`",
    "Report": "As the report contract.",
}
REPORT_SECTIONS = {
    "Files changed": "- tools/x.py",
    "Public signatures changed": "none",
    "Tests changed": "- meta/tests/test_x.py",
    "Accept-when": "| id | status | test |\n|---|---|---|\n| R1.1 | green | test_a |",
    "Decisions": "none",
    "Out-of-scope findings": "- a defect — route: separate task",
    "Gates": "- pytest → exit 0",
    "Commit": "abc1234",
    "For the orchestrator": "Done.",
}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "docs" / "adr").mkdir(parents=True)
    (tmp_path / "docs" / "design").mkdir()
    (tmp_path / "docs" / "adr" / "a.md").write_text("adr\n", encoding="utf-8")
    (tmp_path / "docs" / "design" / "d.md").write_text("design\n", encoding="utf-8")
    return tmp_path


def _document(sections: dict[str, str], title: str = "Brief") -> str:
    return f"# {title}\n\n" + "\n\n".join(f"## {name}\n\n{body}" for name, body in sections.items()) + "\n"


def _refusal(text: str, root: Path) -> str:
    with pytest.raises(brief.BriefError) as caught:
        brief.check_brief(text, root, TEXTS)
    return str(caught.value)


def _with(sections: dict[str, str], name: str, body: str) -> dict[str, str]:
    return {**sections, name: body}


def test_brief_sections(root: Path) -> None:
    brief.check_brief(_document(BRIEF_SECTIONS), root, TEXTS)
    for name in BRIEF_SECTIONS:
        without = {key: value for key, value in BRIEF_SECTIONS.items() if key != name}
        assert f"section {name} is missing" in _refusal(_document(without), root)
    assert "section Goal is missing" in _refusal(_document(_with(BRIEF_SECTIONS, "Goal", "")), root)
    rest = {key: value for key, value in BRIEF_SECTIONS.items() if key not in ("Goal", "Sources")}
    reordered = {"Sources": BRIEF_SECTIONS["Sources"], "Goal": BRIEF_SECTIONS["Goal"], **rest}
    assert "not in the contract's order" in _refusal(_document(reordered), root)
    assert "no checkpoint path" in _refusal(_document(_with(BRIEF_SECTIONS, "Scope", "Owns tools/x.py.")), root)
    assert "no numbered step" in _refusal(_document(_with(BRIEF_SECTIONS, "Do", "Write it.")), root)


def test_report_sections() -> None:
    brief.check_report(_document(REPORT_SECTIONS, "Report"), TEXTS)
    for name in REPORT_SECTIONS:
        without = {key: value for key, value in REPORT_SECTIONS.items() if key != name}
        with pytest.raises(brief.BriefError, match=f"section {name} is missing"):
            brief.check_report(_document(without), TEXTS)
    prose = _with(REPORT_SECTIONS, "Accept-when", "all green")
    with pytest.raises(brief.BriefError, match="no table of criteria"):
        brief.check_report(_document(prose), TEXTS)
    unrouted = _with(REPORT_SECTIONS, "Out-of-scope findings", "- a defect\n- another — route: rejected")
    with pytest.raises(brief.BriefError, match="finding a defect has no route") as caught:
        brief.check_report(_document(unrouted), TEXTS)
    assert len(caught.value.problems) == 1


def test_open_needs_default(root: Path) -> None:
    text = _document(_with(BRIEF_SECTIONS, "Open", "- D-X: which format — the owner"))
    message = _refusal(text, root)
    assert "D-X" in message
    assert "what the stage does until it is answered" in message
    assert "who answers and the default" in _refusal(
        _document(_with(BRIEF_SECTIONS, "Open", "- D-Z: which format")), root
    )
    assert "not 'D-<code>" in _refusal(_document(_with(BRIEF_SECTIONS, "Open", "- which format")), root)
    brief.check_brief(_document(_with(BRIEF_SECTIONS, "Open", "none")), root, TEXTS)


def test_sources_resolve(root: Path) -> None:
    def refused(body: str) -> str:
        return _refusal(_document(_with(BRIEF_SECTIONS, "Sources", body)), root)

    assert "no status" not in refused("- docs/adr/a.md § D14")
    assert "neither a status" in refused("- docs/adr/a.md § D14")
    assert "does not resolve" in refused("- docs/adr/gone.md § D14 — accepted")
    assert "does not resolve" in refused("- `docs/design/gone.md@abc1234`")
    assert "absolute path" in refused("- /etc/hosts — read")
    brief.check_brief(_document(_with(BRIEF_SECTIONS, "Sources", "- https://example.invalid/x — read")), root, TEXTS)
    brief.check_brief(_document(_with(BRIEF_SECTIONS, "Sources", "none")), root, TEXTS)


def test_done_when_expected(root: Path) -> None:
    def refused(body: str) -> str:
        return _refusal(_document(_with(BRIEF_SECTIONS, "Done when", body)), root)

    assert "gate `uv run pytest` in Done when has no expected result" in refused("- R1.1\n- `uv run pytest`")
    assert "no expected result" in refused("- `uv run pytest` →")
    brief.check_brief(_document(_with(BRIEF_SECTIONS, "Done when", "- `uv run pytest -q → exit 0`")), root, TEXTS)
    brief.check_brief(_document(_with(BRIEF_SECTIONS, "Done when", "- `uv run pytest -q` → exit 0")), root, TEXTS)


def test_command_line(root: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = tmp_path / "brief.md"
    good.write_text(_document(BRIEF_SECTIONS), encoding="utf-8")
    assert brief.main(["check-brief", str(good), "--root", str(root)]) == 0
    assert "follows its contract" in capsys.readouterr().out
    bad = tmp_path / "report.md"
    bad.write_text("# Report\n", encoding="utf-8")
    assert brief.main(["check-report", str(bad), "--root", str(root)]) == 1
    assert capsys.readouterr().err.count("error: ") == len(TEXTS["report_sections"])
    assert brief.main(["check-brief", str(tmp_path / "none.md"), "--root", str(root)]) == 1


def _git(repo: Path, *args: str) -> None:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@t",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@t",
        "GIT_CONFIG_GLOBAL": "/dev/null",
    }
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)


def _scope(body: str) -> dict[str, str]:
    """``BRIEF_SECTIONS`` whose Scope holds the checkpoint line and ``body``."""
    return _with(BRIEF_SECTIONS, "Scope", f"Checkpoint: meta/.ergon/A1-x/1/s1.md\n{body}")


def test_a_scope_outside_the_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """R3.1: a Scope naming a path outside the project is refused, the path as written, each once."""
    monkeypatch.setenv("HOME", str(tmp_path.parent / "outside-home"))
    scope = "- `~/.tmp/x`\n- /tmp/x\n- `../sibling/x`\n- /tmp/x"
    with pytest.raises(brief.BriefError) as caught:
        brief.check_brief(_document(_scope(scope)), tmp_path, TEXTS)
    problems = [problem for problem in caught.value.problems if ", which is outside" in problem]
    assert len(problems) == 3
    for name, problem in zip(("~/.tmp/x", "/tmp/x", "../sibling/x"), problems, strict=True):
        assert f"Scope names {name}," in problem
        assert ".tmp/" in problem and "Out of scope" in problem


def test_the_main_checkout_is_inside(tmp_path: Path) -> None:
    """R3.2: a brief for a linked worktree passes when its checkpoint sits in the main checkout's ergon."""
    main = tmp_path / "my proj"
    (main / "docs" / "adr").mkdir(parents=True)
    (main / "docs" / "design").mkdir()
    (main / "docs" / "adr" / "a.md").write_text("adr\n", encoding="utf-8")
    (main / "docs" / "design" / "d.md").write_text("design\n", encoding="utf-8")
    _git(main, "init", "-q", "-b", "main")
    _git(main, "add", ".")
    _git(main, "commit", "-qm", "i")
    worktree = main / ".worktrees" / "A98-x.1"
    _git(main, "worktree", "add", "-q", str(worktree), "-b", "_aitna/A98-x.1")
    scope = f"Checkpoint: {main}/_aitna/.ergon/A98-x/1/handover/3/REPORT.md\nOwns tools/x.py."
    brief.check_brief(_document(_with(BRIEF_SECTIONS, "Scope", scope)), worktree, TEXTS)
    climbing = "Checkpoint: ../../_aitna/.ergon/A98-x/1/handover/3/REPORT.md"
    brief.check_brief(_document(_with(BRIEF_SECTIONS, "Scope", climbing)), worktree, TEXTS)
    assert "Scope names ../../../x," in _refusal(_document(_scope("- ../../../x")), worktree)


def test_a_scope_path_word(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """What is a path in Scope: the word rules of the design, each once."""
    monkeypatch.setenv("HOME", str(root.parent / "outside-home"))

    def accepted(body: str) -> None:
        brief.check_brief(_document(_scope(body)), root, TEXTS)

    def refused(body: str) -> str:
        return _refusal(_document(_scope(body)), root)

    accepted("- types `/clear` and /compact")
    accepted("- `//x/y` comment")
    accepted("- about ~5 files, `~`, `~bob/x`, `~x/y`")
    accepted("- / and 1/2")
    accepted("- https://a.example/tmp/x and http://b/c")
    accepted("- src/a.py and src/../src/a")
    assert "Scope names /tmp," in refused("- `/tmp`")
    assert "Scope names /tmp/x," in refused("- /tmp/x.")
    assert "Scope names /tmp/y," in refused("- /tmp/y:")
    assert "Scope names ~/x," in refused("- `~/x`")
    assert "Scope names ~/," in refused("- ~/")
    assert "Scope names $HOME/x," in refused("- `$HOME/x`")
    assert "Scope names ${HOME}/y," in refused("- `${HOME}/y`")
    assert "Scope names file:///tmp/x," in refused("- file:///tmp/x")


def test_a_scope_tree_path_with_a_space(tmp_path: Path) -> None:
    """A tree whose path holds white space is read whole: the word continues after the tree path."""
    root = tmp_path / "my proj"
    (root / "docs" / "adr").mkdir(parents=True)
    (root / "docs" / "design").mkdir()
    (root / "docs" / "adr" / "a.md").write_text("adr\n", encoding="utf-8")
    (root / "docs" / "design" / "d.md").write_text("design\n", encoding="utf-8")
    brief.check_brief(_document(_scope(f"- write in {root}/src only\n- {root} itself")), root, TEXTS)
    message = _refusal(_document(_scope(f"- `{root}2/x`")), root)
    assert f"Scope names {root}2/x," in message


def test_scope_paths_read_trees_once(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The trees are read once for a check, and only when Scope holds a path that needs them."""
    calls: list[Path] = []
    real = task_check.park.project_trees

    def counting(path: Path):
        calls.append(path)
        return real(path)

    monkeypatch.setattr(task_check.park, "project_trees", counting)
    brief.check_brief(_document(BRIEF_SECTIONS), root, TEXTS)
    assert calls == []
    with pytest.raises(brief.BriefError):
        brief.check_brief(_document(_scope("- `/tmp/x`")), root, TEXTS)
    assert len(calls) == 1
