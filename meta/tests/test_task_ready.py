"""A94.1: ``tools/tasks/task_ready.py`` and the ``task`` verbs — one test per scenario of the specification's R5."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_TOOLS = Path(__file__).resolve().parents[2] / "tools"
for _entry in (_TOOLS, _TOOLS / "tasks"):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

import task as task_tool  # noqa: E402
import task_check  # noqa: E402
import task_model  # noqa: E402
import task_ready  # noqa: E402

CONTRACT = task_check.contract_texts()
GOOD = (
    task_model.Section("Goal", ("Build it.",)),
    task_model.Section("Scope", ("Owns tools/x.py.",)),
    task_model.Section("Done when", ("- `uv run pytest -q → exit 0`",)),
)


class Judge:
    """A stand-in for the judged half: it records each call, and so shows whether a model would have been asked."""

    def __init__(self) -> None:
        self.calls: list[task_model.Task] = []

    def __call__(self, task: task_model.Task) -> task_ready.Readiness:
        self.calls.append(task)
        return task_ready.Readiness(ready=True, judged=True)


def test_mechanical_first(tmp_path: Path) -> None:
    context = task_check.CheckContext(tmp_path)
    judge = Judge()
    failing = task_model.Task("local:A1", "t", "active", GOOD[:2])
    verdict = task_ready.assess(failing, "task", context, CONTRACT, judge)
    assert verdict.ready is False
    assert "Done when" in verdict.problems[0]
    assert judge.calls == []
    passing = task_model.Task("local:A1", "t", "active", GOOD)
    assert task_ready.assess(passing, "task", context, CONTRACT, judge).judged is True
    assert judge.calls == [passing]
    assert task_ready.assess(passing, "task", context, CONTRACT) == task_ready.Readiness(ready=True)


def test_ready_verb_reports_not_ready(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    dev = tmp_path / "_aitna"
    dev.mkdir()
    (dev / "TASKS.md").write_text("- A1 · bare task · active · only a goal\n", encoding="utf-8")
    assert task_tool.main(["ready", "local:A1", "--root", str(tmp_path)]) == 1
    captured = capsys.readouterr()
    assert "not ready" in captured.err
    assert "Scope" in captured.err
    assert captured.out == ""
    assert task_tool.main(["check", "local:A1", "--root", str(tmp_path)]) == 1
    assert "section Scope is missing" in capsys.readouterr().err
    assert task_tool.main(["check", "jira:X-1", "--root", str(tmp_path)]) == 1
    assert "[trackers.jira]" in capsys.readouterr().err
