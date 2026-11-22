"""A86.1: ``tools/park/checkpoint.py`` — one test per scenario of the specification's R1, R2 and R5.

The scenarios are in ``docs/design/work-orchestration/sessions-and-checkpoints.spec.md``. Each test builds a
small project (an ``AGENTS.md``, a dev root ``_aitna`` and an ergon folder) in a temporary folder.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

_AKMON = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location("checkpoint_tool", _AKMON / "tools" / "park" / "checkpoint.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # a dataclass resolves its module by name
    spec.loader.exec_module(module)
    return module


checkpoint = _load()
park = checkpoint.park
TEXTS = checkpoint._texts()
ERGON_A = "C5-alpha"
ERGON_B = "C6-beta"


@pytest.fixture(autouse=True)
def _isolated_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep git inside the test's own folder: no outer repository, no inherited git environment."""
    for variable in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))


def _project(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    (root / "_aitna" / ".ergon" / ERGON_A).mkdir(parents=True)
    (root / "_aitna" / ".ergon" / ERGON_B).mkdir(parents=True)
    (root / "AGENTS.md").write_text("# agents\n", encoding="utf-8")
    return root


def _text(session: str = "s1", unit: str = "C5.1", state: str = "working", parent: str = "—", **extra: str) -> str:
    header = {
        "session": session,
        "harness": "claude",
        "model": "opus@high",
        "role": "engineer",
        "style": "delegating",
        "actor": "developer",
        "unit": unit,
        "parent": parent,
        "worktree": "—",
        "branch": "—",
        "base": "abc1234",
        "brief": "—",
        "report": "—",
        "state": state,
        "next": "write the tests",
    }
    lines = ["---", *(f"{key}: {value}" for key, value in header.items())]
    lines.extend(f"{key}: {value}" for key, value in extra.items())
    lines.extend(["---", "", "# Checkpoint", ""])
    sections = {
        "Goal": ["Build the checkpoint"],
        "Decisions": ["- D-X a -> ADR 0034/D14"],
        "Open": ["D-Y"],
        "Next": ["run the tests"],
        "Continue": ["Start from the checkpoint."],
    }
    for name, content in sections.items():
        lines.extend([f"## {name}", "", *content, ""])
    return "\n".join(lines)


def _write(root: Path, text: str, writer: str = "s1") -> Path:
    return checkpoint.write_checkpoint(text, writer, root, TEXTS)


def _git(cwd: Path, *args: str) -> None:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid"}
    env |= {"GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, env=env)


def test_written_through_main_checkout(tmp_path: Path) -> None:
    root = _project(tmp_path)
    _git(root, "init", "-q")
    _git(root, "add", "AGENTS.md")
    _git(root, "commit", "-q", "-m", "init")
    worktree = root / ".worktrees" / "C5-alpha.1"
    _git(root, "worktree", "add", "-q", str(worktree), "-b", "_aitna/C5-alpha.1")
    path = checkpoint.write_checkpoint(_text(), "s1", worktree, TEXTS)
    assert path == root.resolve() / "_aitna" / ".ergon" / ERGON_A / "sessions" / "s1.md"
    assert not (worktree / "_aitna" / ".ergon").exists()
    _found, read = checkpoint.read_checkpoint(root, "s1", TEXTS)
    assert read.header.unit == "C5.1"
    assert read.header.next_action == "write the tests"


def test_unknown_field_refused(tmp_path: Path) -> None:
    root = _project(tmp_path)
    with pytest.raises(park.ParkError, match="mood"):
        _write(root, _text(mood="fine"))


def test_git_facts_and_dates_refused(tmp_path: Path) -> None:
    root = _project(tmp_path)
    with pytest.raises(checkpoint.CheckpointError, match="changed"):
        _write(root, _text(changed="a.py"))
    with pytest.raises(checkpoint.CheckpointError, match="date"):
        _write(root, _text(date="today"))
    with pytest.raises(checkpoint.CheckpointError, match="saved_at"):
        _write(root, _text(saved_at="x"))
    assert not list((root / "_aitna" / ".ergon").rglob("*.md"))


def test_size_cap(tmp_path: Path) -> None:
    root = _project(tmp_path)
    many = "\n".join(f"- D-{n} a -> somewhere" for n in range(79))
    text = _text().replace("- D-X a -> ADR 0034/D14", many)
    with pytest.raises(checkpoint.CheckpointError, match=r"over the cap of 60.*Decisions \(79\)"):
        _write(root, text)
    # a body at the cap passes
    _write(root, _text().replace("- D-X a -> ADR 0034/D14", "\n".join(f"- D-{n} a" for n in range(55))))


def test_no_unit(tmp_path: Path) -> None:
    root = _project(tmp_path)
    path = _write(root, _text(unit="—"))
    assert path == root.resolve() / "_aitna" / ".ergon" / "sessions" / "s1.md"
    assert "unit: —" in path.read_text(encoding="utf-8")
    names = park._ergon_names(root)
    assert "sessions" not in names
    assert names == [ERGON_A, ERGON_B]


def test_move_between_ergons(tmp_path: Path) -> None:
    root = _project(tmp_path)
    old = _write(root, _text(unit="C5.1"))
    old_text = "_aitna/.ergon/C5-alpha/sessions/s1.md"
    new = _write(root, _text(unit="C6", parent=old_text))
    new_text = "_aitna/.ergon/C6-beta/sessions/s1.md"
    moved = checkpoint.parse_checkpoint(old.read_text(encoding="utf-8"), "old", TEXTS)
    assert (moved.header.state, moved.header.next_action) == ("moved", new_text)
    fresh = checkpoint.parse_checkpoint(new.read_text(encoding="utf-8"), "new", TEXTS)
    assert (fresh.header.parent, fresh.header.state) == (old_text, "working")
    _found, live = checkpoint.read_checkpoint(root, "s1", TEXTS)
    assert live.header.unit == "C6"


def test_one_live_file(tmp_path: Path) -> None:
    root = _project(tmp_path)
    _write(root, _text(unit="C5.1"))
    with pytest.raises(checkpoint.CheckpointError, match="already has a live checkpoint"):
        _write(root, _text(unit="C6"))
    with pytest.raises(checkpoint.CheckpointError, match="already has a live checkpoint"):
        _write(root, _text(unit="—"))
    # the same file is rewritten, not refused
    _write(root, _text(unit="C5.2"))


def test_rows_stay_local(tmp_path: Path) -> None:
    root = _project(tmp_path)
    local = root / "_aitna" / ".local"
    local.mkdir()
    (local / "rows.jsonl").write_text("{}\n", encoding="utf-8")
    before = sorted(
        path.relative_to(root).as_posix() for path in (root / "_aitna").rglob("*") if ".local" in path.parts
    )
    _write(root, _text(unit="—"))
    after = sorted(path.relative_to(root).as_posix() for path in (root / "_aitna").rglob("*") if ".local" in path.parts)
    assert before == after
    assert (local / "rows.jsonl").read_text(encoding="utf-8") == "{}\n"


def test_one_writer(tmp_path: Path) -> None:
    root = _project(tmp_path)
    with pytest.raises(checkpoint.CheckpointError, match="session s2 may not write the checkpoint of session s1"):
        _write(root, _text(session="s1"), writer="s2")
    assert not list((root / "_aitna" / ".ergon").rglob("*.md"))


def test_continue_links_parent(tmp_path: Path) -> None:
    root = _project(tmp_path)
    parent_path = _write(root, _text(session="a1"), writer="a1")
    header = checkpoint.CheckpointHeader(
        session="b2", harness="codex", unit="—", state="working", next_action="—", model="sol"
    )
    path, prompt = checkpoint.continue_checkpoint("a1", header, root, TEXTS)
    assert prompt == "Start from the checkpoint."
    child = checkpoint.parse_checkpoint(path.read_text(encoding="utf-8"), "child", TEXTS)
    assert child.header.parent == "_aitna/.ergon/C5-alpha/sessions/a1.md"
    assert child.header.unit == "C5.1"
    assert child.body.goal == "Build the checkpoint"
    assert parent_path.is_file()
    assert checkpoint.parse_checkpoint(parent_path.read_text(encoding="utf-8"), "p", TEXTS).header.state == "working"
    with pytest.raises(checkpoint.CheckpointError, match="own checkpoint"):
        checkpoint.continue_checkpoint("b2", header, root, TEXTS)


def test_render_is_canonical(tmp_path: Path) -> None:
    root = _project(tmp_path)
    path = _write(root, _text())
    stored = path.read_text(encoding="utf-8")
    parsed = checkpoint.parse_checkpoint(stored, "x", TEXTS)
    assert checkpoint.render_checkpoint(parsed, TEXTS) == stored


def test_command_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _project(tmp_path)
    source = tmp_path / "in.md"
    source.write_text(_text(), encoding="utf-8")
    assert checkpoint.main(["write", "--writer", "s1", "--file", str(source), "--root", str(root)]) == 0
    assert capsys.readouterr().out.strip() == "_aitna/.ergon/C5-alpha/sessions/s1.md"
    assert checkpoint.main(["read", "s1", "--root", str(root)]) == 0
    assert "session: s1" in capsys.readouterr().out
    assert checkpoint.main(["write", "--writer", "s9", "--file", str(source), "--root", str(root)]) == 1
    assert capsys.readouterr().err.startswith("error: session s9 may not write")
