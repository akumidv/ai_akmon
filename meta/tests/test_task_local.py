"""A94.1: ``tools/tasks/task_local.py`` — one test per scenario of the specification's R3."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_TOOLS = Path(__file__).resolve().parents[2] / "tools"
for _entry in (_TOOLS, _TOOLS / "tasks"):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

import task_local  # noqa: E402
import task_model  # noqa: E402
import task_registry  # noqa: E402

TEXTS = task_model.task_texts()

BACKLOG = """# Backlog

- A1 · the plain task · active · build the plain thing
- A2[#7] · the described task · blocked (after A1) · build the described thing · [detail](tasks/A2-described.md)
- A3 · the linked-away task · deferred · a goal · [design](https://example.invalid/design)
"""
DETAIL = """Spec: docs/design/x.spec.md

## Goal

Build the described thing, measured by its test.

## Scope

Owns tools/described.py.

## Done when

- R1.1
"""


@pytest.fixture
def root(tmp_path: Path) -> Path:
    dev = tmp_path / "_aitna"
    (dev / "tasks").mkdir(parents=True)
    (dev / "TASKS.md").write_text(BACKLOG, encoding="utf-8")
    (dev / "tasks" / "A2-described.md").write_text(DETAIL, encoding="utf-8")
    return tmp_path


def _read(root: Path, key: str) -> task_model.Task:
    context = task_registry.Context(root, {}, TEXTS)
    return task_local.create_adapter(task_registry.Resource("local", "local"), context).read(key)


def test_row_read(root: Path) -> None:
    task = _read(root, "A1")
    assert task.id == "local:A1"
    assert task.title == "the plain task"
    assert task.status == "active"
    assert [(section.name, section.lines) for section in task.description] == [("Goal", ("build the plain thing",))]
    assert (task.spec, task.scale, task.events, task.decisions) == ("", "", (), ())
    assert _read(root, "A2").status == "blocked"  # the bracketed issue link is provenance, not the id
    assert _read(root, "A3").description[0].lines == ("a goal",)  # an outside link is no detail file


def test_detail_sections(root: Path) -> None:
    task = _read(root, "A2")
    assert [section.name for section in task.description] == ["Goal", "Scope", "Done when"]
    assert task.description[0].lines == ("Build the described thing, measured by its test.",)
    assert task.spec == "docs/design/x.spec.md"
    plan = root / "_aitna" / ".ergon" / "A1-plain"
    plan.mkdir(parents=True)
    (plan / "PLAN.md").write_text(
        "---\nid: A1\nname: plain\nspec: docs/design/y.spec.md\nscale: small\n---\n# Plan\n", encoding="utf-8"
    )
    planned = _read(root, "A1")
    assert (planned.spec, planned.scale) == ("docs/design/y.spec.md", "small")


def test_unknown_id(root: Path) -> None:
    with pytest.raises(task_model.TaskError) as caught:
        _read(root, "A99")
    assert "local:A99" in str(caught.value)
    assert "_aitna/TASKS.md" in str(caught.value)
    (root / "_aitna" / "TASKS.md").unlink()
    with pytest.raises(task_model.TaskError, match=r"_aitna/TASKS\.md"):
        _read(root, "A1")
