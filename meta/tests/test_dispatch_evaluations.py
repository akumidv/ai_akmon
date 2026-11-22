"""A85.2: the evaluation row — one test per scenario of the specification's R10.1, R10.2, R10.4 and R10.5.

The scenarios are in ``docs/design/work-orchestration/launch-and-routing.spec.md``. The rows are the launch
layer's (``tools/model_routing/launch.py``); the JavaScript twin is ``js/tools/model_routing/launch.mjs``
(``launch.test.mjs`` carries R10.1's twin). No test starts a real carrier.
"""

from __future__ import annotations

import dataclasses
import json
import re
import sys
from pathlib import Path

import pytest

_AKMON = next(
    parent for parent in Path(__file__).resolve().parents if (parent / "hooks").is_dir() and (parent / "bin").is_dir()
)
_ROUTING_DIR = _AKMON / "tools" / "model_routing"
if str(_ROUTING_DIR) not in sys.path:
    sys.path.insert(0, str(_ROUTING_DIR))

import launch  # noqa: E402
import routing  # noqa: E402

#: Field names that would hold a time of day, and the suffixes that mark one.
_TIME_NAMES = {"time", "timestamp", "date", "at", "created", "updated", "written", "started", "finished", "ts"}
_TIME_SUFFIXES = ("_at", "_date", "_time", "_timestamp")


def _request(call_id: str, **overrides: object) -> launch.CallRequest:
    fields: dict[str, object] = {
        "call_id": call_id,
        "operation": "review",
        "target": routing.LaunchTarget("codex", "sol", "high"),
        "prompt": "héllo",
        "role": "auditor",
    }
    return launch.CallRequest(**{**fields, **overrides})


def _row(call_id: str, served_model: str | None = "sol") -> launch.EvaluationRow:
    return launch.evaluation_row(_request(call_id), served_model, 120)


def test_append_only(tmp_path: Path):
    path = tmp_path / ".local" / launch.EVALUATIONS_FILE
    launch.append_evaluation(_row("call-a"), path)
    first = path.read_bytes()
    launch.append_evaluation(_row("call-b"), path)
    launch.append_evaluation(_row("call-c", None), path)
    assert path.read_bytes().startswith(first)
    assert path.read_bytes().count(b"\n") == 3
    assert [row.call_id for row in launch.read_evaluations(path)] == ["call-a", "call-b", "call-c"]
    assert first == (
        b'{"call_id":"call-a","operation":"review","role":"auditor","target_kind":"headless","carrier":"codex",'
        b'"model":"sol","effort":"high","tokens":null,"context_bytes":6,"wall_ms":120}\n'
    )


def test_unknown_model(tmp_path: Path):
    path = tmp_path / launch.EVALUATIONS_FILE
    assert _row("call-a", None).model == "unknown"
    assert _row("call-b", "").model == "unknown"
    assert _row("call-c", "gpt-6.1-sol").model == "gpt-6.1-sol"
    launch.append_evaluation(_row("call-a", None), path)
    assert json.loads(path.read_text(encoding="utf-8"))["model"] == "unknown"
    assert launch.evaluations_path(tmp_path) == tmp_path / "_aitna" / ".local" / launch.EVALUATIONS_FILE


def test_torn_tail_ignored(tmp_path: Path):
    path = tmp_path / launch.EVALUATIONS_FILE
    launch.append_evaluation(_row("call-a"), path)
    launch.append_evaluation(_row("call-b"), path)
    whole = path.read_bytes()
    path.write_bytes(whole + render_prefix("call-c"))
    assert [row.call_id for row in launch.read_evaluations(path)] == ["call-a", "call-b"]
    launch.append_evaluation(_row("call-d"), path)
    assert [row.call_id for row in launch.read_evaluations(path)] == ["call-a", "call-b", "call-d"]
    assert path.read_bytes().startswith(whole)
    assert launch.read_evaluations(tmp_path / "missing.jsonl") == []


def render_prefix(call_id: str) -> bytes:
    """Half of a row's line: what an interrupted write leaves."""
    line = launch.render_row(_row(call_id))
    return line[: len(line) // 2].encode("utf-8")


def test_a_whole_row_that_is_not_a_call_row_is_refused(tmp_path: Path):
    path = tmp_path / launch.EVALUATIONS_FILE
    launch.append_evaluation(_row("call-a"), path)
    with path.open("a", encoding="utf-8") as handle:
        handle.write('{"call_id":"call-a","outcome":"passed","label_source":"gate"}\n')
    assert [row.call_id for row in launch.read_evaluations(path)] == ["call-a"]
    with path.open("a", encoding="utf-8") as handle:
        handle.write('{"call_id":"call-b"}\n')
    with pytest.raises(ValueError, match="line 3 is not an evaluation row"):
        launch.read_evaluations(path)


def test_no_time_fields(tmp_path: Path):
    names = [field.name for field in dataclasses.fields(launch.EvaluationRow)]
    assert not _TIME_NAMES & set(names)
    assert not [name for name in names if name.endswith(_TIME_SUFFIXES)]
    path = tmp_path / launch.EVALUATIONS_FILE
    launch.append_evaluation(_row("call-a"), path)
    text = path.read_text(encoding="utf-8")
    assert list(json.loads(text)) == names
    assert not re.search(r"\d{4}-\d{2}-\d{2}|\d{10,}", text)
