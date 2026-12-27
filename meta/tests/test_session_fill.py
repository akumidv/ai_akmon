"""Unit tests for the context fill a peer's harness record holds (``tools/model_routing/session_fill.py``).

Every record here is written by the test: the reader finds the peer's session among the project's,
picks the one whose own tool call acknowledges the assignment, and reads the fill off its newest
model call or compaction. Nothing starts a real session.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

_AKMON = Path(__file__).resolve().parents[2]
for _folder in (_AKMON / "tools" / "model_routing", _AKMON):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import session_fill  # noqa: E402

from common import transcripts  # noqa: E402


def _at(day: int) -> datetime:
    return datetime(2026, 10, day, 12, 0, 0, tzinfo=UTC)


def _write(path: Path, records: list[dict]) -> Path:
    """One JSONL file, each record a line, stamped after the request's ``since``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(("\n".join(json.dumps(record) for record in records) + "\n").encode("utf-8"))
    os.utime(path, (_at(5).timestamp(), _at(5).timestamp()))
    return path


def _request(tmp_path: Path, **overrides: object) -> session_fill.FillRequest:
    fields: dict = {
        "layout": "chats",
        "root": tmp_path / "proj",
        "since": _at(1),
        "acks": ("ACK call-0123456789 1",),
        "session_id": "",
        "claude_home": None,
        "codex_home": None,
        "qwen_home": tmp_path / "home",
    }
    fields.update(overrides)
    return session_fill.FillRequest(**fields)


def _fill(tokens: int | None, window: int | None, *, estimated: bool = False, unknown: str = ""):
    """The expected :class:`session_fill.Fill`, its fields spelled out."""
    return session_fill.Fill(tokens=tokens, window=window, estimated=estimated, unknown=unknown)


def _qwen_chat(tmp_path: Path, root: Path, name: str) -> Path:
    return tmp_path / "home" / "projects" / transcripts.munged_project_dir(root) / "chats" / f"{name}.jsonl"


def _claude_chat(tmp_path: Path, root: Path, name: str) -> Path:
    return transcripts.transcripts_dir(root, tmp_path / "home") / f"{name}.jsonl"


def _codex_chat(tmp_path: Path) -> Path:
    return tmp_path / "home" / "sessions" / "r.jsonl"


def _qwen_ack(text: str = "ACK call-0123456789 1") -> dict:
    return {
        "type": "assistant",
        "message": {"parts": [{"functionCall": {"id": "c1", "name": "write_file", "args": {"content": text}}}]},
    }


def _qwen_call(tokens: object, window: object) -> dict:
    return {
        "type": "assistant",
        "model": "qwen4-35b",
        "message": {"parts": [{"text": "hi"}]},
        "usageMetadata": {"promptTokenCount": tokens},
        "contextWindowSize": window,
    }


def _qwen_compact(tokens: object) -> dict:
    return {"type": "system", "subtype": "chat_compression", "systemPayload": {"info": {"newTokenCount": tokens}}}


def _claude_ack(text: str = "ACK call-0123456789 1") -> dict:
    return {
        "type": "assistant",
        "message": {
            "model": "claude-x",
            "content": [{"type": "tool_use", "id": "t1", "name": "Write", "input": {"content": text}}],
        },
    }


def _claude_call(tokens: object) -> dict:
    return {
        "type": "assistant",
        "message": {
            "model": "claude-x",
            "content": [{"type": "text", "text": "hi"}],
            "usage": {
                "input_tokens": tokens,
                "cache_read_input_tokens": 0,
                "cache_creation_input_tokens": 0,
            },
        },
    }


def _claude_compact(tokens: object) -> dict:
    return {"type": "system", "subtype": "compact_boundary", "compactMetadata": {"postTokens": tokens}}


def _codex_ack(text: str = "ACK call-0123456789 1") -> dict:
    return {
        "type": "response_item",
        "payload": {"type": "function_call", "name": "write_file", "arguments": json.dumps({"content": text})},
    }


def _codex_rollout(records: list[dict], root: Path, session: str = "codex-mine") -> list[dict]:
    return [{"type": "session_meta", "payload": {"id": session, "cwd": str(root), "source": "cli"}}, *records]


def _codex_call(tokens: object, window: object) -> dict:
    return {
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {"last_token_usage": {"input_tokens": tokens}, "model_context_window": window},
        },
    }


def _codex_compact() -> dict:
    return {"type": "event_msg", "payload": {"type": "context_compacted"}}


# the three harnesses, read from their own record shapes


def test_the_qwen_model_call_gives_the_fill_and_the_window(tmp_path):
    root = tmp_path / "proj"
    _write(_qwen_chat(tmp_path, root, "aaa"), [_qwen_ack(), _qwen_call(30501, 1046528)])
    assert session_fill.peer_fill(_request(tmp_path)) == _fill(30501, 1046528)


def test_the_claude_model_call_gives_the_fill_without_a_window(tmp_path):
    root = tmp_path / "proj"
    _write(_claude_chat(tmp_path, root, "aaa"), [_claude_ack(), _claude_call(40000)])
    request = _request(tmp_path, layout="messages", claude_home=tmp_path / "home", qwen_home=None)
    assert session_fill.peer_fill(request) == _fill(40000, None)


def test_the_codex_token_count_gives_the_fill_and_the_window(tmp_path):
    root = tmp_path / "proj"
    root.mkdir(parents=True, exist_ok=True)
    _write(_codex_chat(tmp_path), _codex_rollout([_codex_ack(), _codex_call(150000, 258400)], root))
    request = _request(tmp_path, layout="rollout", codex_home=tmp_path / "home", qwen_home=None)
    assert session_fill.peer_fill(request) == _fill(150000, 258400)


# a compaction as the newest record


def test_a_qwen_compaction_is_an_estimate_with_the_window_of_the_call_before_it(tmp_path):
    root = tmp_path / "proj"
    _write(_qwen_chat(tmp_path, root, "aaa"), [_qwen_call(30501, 1046528), _qwen_ack(), _qwen_compact(61648)])
    assert session_fill.peer_fill(_request(tmp_path)) == _fill(61648, 1046528, estimated=True)


def test_a_claude_compaction_is_an_estimate_too(tmp_path):
    root = tmp_path / "proj"
    _write(_claude_chat(tmp_path, root, "aaa"), [_claude_ack(), _claude_compact(50000)])
    request = _request(tmp_path, layout="messages", claude_home=tmp_path / "home", qwen_home=None)
    assert session_fill.peer_fill(request) == _fill(50000, None, estimated=True)


def test_a_model_call_after_a_compaction_wins(tmp_path):
    root = tmp_path / "proj"
    _write(_qwen_chat(tmp_path, root, "aaa"), [_qwen_ack(), _qwen_compact(61648), _qwen_call(30501, 1046528)])
    assert session_fill.peer_fill(_request(tmp_path)) == _fill(30501, 1046528)


def test_a_codex_compaction_without_a_token_after_it_is_unknown(tmp_path):
    root = tmp_path / "proj"
    root.mkdir(parents=True, exist_ok=True)
    _write(_codex_chat(tmp_path), _codex_rollout([_codex_ack(), _codex_call(150000, 258400), _codex_compact()], root))
    request = _request(tmp_path, layout="rollout", codex_home=tmp_path / "home", qwen_home=None)
    assert session_fill.peer_fill(request).unknown == session_fill.NO_FILL


def test_a_codex_token_after_a_compaction_is_read(tmp_path):
    root = tmp_path / "proj"
    root.mkdir(parents=True, exist_ok=True)
    _write(_codex_chat(tmp_path), _codex_rollout([_codex_ack(), _codex_compact(), _codex_call(90000, 258400)], root))
    request = _request(tmp_path, layout="rollout", codex_home=tmp_path / "home", qwen_home=None)
    assert session_fill.peer_fill(request) == _fill(90000, 258400)


# which record it is


def test_two_matching_records_are_an_unknown_fill(tmp_path):
    root = tmp_path / "proj"
    _write(_qwen_chat(tmp_path, root, "aaa"), [_qwen_ack(), _qwen_call(1, 10)])
    _write(_qwen_chat(tmp_path, root, "bbb"), [_qwen_ack(), _qwen_call(2, 10)])
    assert session_fill.peer_fill(_request(tmp_path)).unknown == session_fill.MANY_RECORDS


def test_no_match_is_an_unknown_fill(tmp_path):
    root = tmp_path / "proj"
    _write(_qwen_chat(tmp_path, root, "aaa"), [_qwen_call(1, 10)])
    assert session_fill.peer_fill(_request(tmp_path)).unknown == session_fill.NO_RECORD


def test_the_calling_session_is_never_a_candidate(tmp_path):
    root = tmp_path / "proj"
    _write(_qwen_chat(tmp_path, root, "aaa"), [_qwen_ack(), _qwen_call(1, 10)])
    request = _request(tmp_path, session_id="aaa")
    assert session_fill.peer_fill(request).unknown == session_fill.NO_RECORD


def test_an_id_only_in_a_user_message_is_not_a_record(tmp_path):
    root = tmp_path / "proj"
    user = {"type": "user", "message": {"parts": [{"text": "If the report already starts with ACK call-0123456789 1"}]}}
    _write(_qwen_chat(tmp_path, root, "aaa"), [user, _qwen_call(1, 10)])
    assert session_fill.peer_fill(_request(tmp_path)).unknown == session_fill.NO_RECORD


def test_an_earlier_incarnation_counts(tmp_path):
    root = tmp_path / "proj"
    _write(_qwen_chat(tmp_path, root, "aaa"), [_qwen_ack("ACK call-0123456789 1"), _qwen_call(1, 10)])
    request = _request(tmp_path, acks=("ACK call-0123456789 1", "ACK call-0123456789 2"))
    assert session_fill.peer_fill(request).tokens == 1


def test_a_layout_without_a_reader_is_unknown(tmp_path):
    assert session_fill.peer_fill(_request(tmp_path, layout="")).unknown == session_fill.NO_READER


# malformed records and lines


def test_a_malformed_number_is_passed_over(tmp_path):
    root = tmp_path / "proj"
    _write(
        _qwen_chat(tmp_path, root, "aaa"),
        [_qwen_ack(), _qwen_call(tokens=True, window=10), _qwen_call(-1, 10), _qwen_call("12", 10), _qwen_call(7, 10)],
    )
    assert session_fill.peer_fill(_request(tmp_path)) == _fill(7, 10)


def test_a_malformed_window_is_an_absent_window(tmp_path):
    root = tmp_path / "proj"
    _write(_qwen_chat(tmp_path, root, "aaa"), [_qwen_ack(), _qwen_call(7, "big")])
    assert session_fill.peer_fill(_request(tmp_path)) == _fill(7, None)


def test_a_malformed_fill_leaves_the_fill_unknown(tmp_path):
    root = tmp_path / "proj"
    _write(_qwen_chat(tmp_path, root, "aaa"), [_qwen_ack(), _qwen_call(None, 10)])
    assert session_fill.peer_fill(_request(tmp_path)).unknown == session_fill.NO_FILL


def test_a_torn_line_and_a_line_that_is_not_utf8_are_passed_over(tmp_path):
    root = tmp_path / "proj"
    path = _qwen_chat(tmp_path, root, "aaa")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(
        json.dumps(_qwen_ack()).encode("utf-8")
        + b"\n"
        + json.dumps(_qwen_call(7, 10)).encode("utf-8")
        + b"\n"
        + b'{"type": "assistant", "message"'  # torn: the harness was writing it
        + b"\n"
        + b"\xff\xfe not utf-8\n"
    )
    os.utime(path, (_at(5).timestamp(), _at(5).timestamp()))
    assert session_fill.peer_fill(_request(tmp_path)) == _fill(7, 10)


def test_a_window_of_zero_is_an_absent_window(tmp_path):
    root = tmp_path / "proj"
    _write(_qwen_chat(tmp_path, root, "aaa"), [_qwen_ack(), _qwen_call(1000, 0)])
    assert session_fill.peer_fill(_request(tmp_path)) == _fill(1000, None)


def test_a_synthetic_record_is_not_a_model_call(tmp_path):
    root = tmp_path / "proj"
    synthetic = {
        "type": "assistant",
        "message": {
            "model": "<synthetic>",
            "usage": {"input_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
        },
    }
    _write(_claude_chat(tmp_path, root, "aaa"), [_claude_ack(), synthetic])
    request = _request(tmp_path, layout="messages", claude_home=tmp_path / "home", qwen_home=None)
    assert session_fill.peer_fill(request).unknown == session_fill.NO_FILL


def test_a_line_that_throws_the_reader_is_passed_over(tmp_path):
    root = tmp_path / "proj"
    path = _qwen_chat(tmp_path, root, "aaa")
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        json.dumps(_qwen_ack()),
        json.dumps(_qwen_call(7, 10)),
        '{"type": "assistant", "usageMetadata": {"promptTokenCount": ' + "9" * 5000 + "}}",
        '{"a":' + "[" * 20000 + "]" * 20000 + "}",
    ]
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    os.utime(path, (_at(5).timestamp(), _at(5).timestamp()))
    assert session_fill.peer_fill(_request(tmp_path)) == _fill(7, 10)


def test_a_number_with_no_fractional_part_counts_however_written(tmp_path):
    root = tmp_path / "proj"
    path = _qwen_chat(tmp_path, root, "aaa")
    path.parent.mkdir(parents=True, exist_ok=True)

    def with_call(tokens: str) -> None:
        path.write_bytes(
            (
                json.dumps(_qwen_ack())
                + "\n"
                + '{"type": "assistant", "usageMetadata": {"promptTokenCount": '
                + tokens
                + '}, "contextWindowSize": 10}\n'
            ).encode("utf-8")
        )
        os.utime(path, (_at(5).timestamp(), _at(5).timestamp()))

    # 2000.0 and 2e5: numbers with no fractional part, however they are written
    with_call("2000.0")
    assert session_fill.peer_fill(_request(tmp_path)) == _fill(2000, 10)
    with_call("2e5")
    assert session_fill.peer_fill(_request(tmp_path)) == _fill(200000, 10)
    # over the safe bound, or with a fraction: malformed
    with_call("9007199254740993")
    assert session_fill.peer_fill(_request(tmp_path)).unknown == session_fill.NO_FILL
    with_call("2000.5")
    assert session_fill.peer_fill(_request(tmp_path)).unknown == session_fill.NO_FILL


def test_a_file_that_vanishes_before_its_read_is_not_a_candidate(tmp_path, monkeypatch):
    root = tmp_path / "proj"
    gone = _write(_qwen_chat(tmp_path, root, "aaa"), [_qwen_ack(), _qwen_call(1, 10)])
    _write(_qwen_chat(tmp_path, root, "bbb"), [_qwen_call(2, 10)])  # no ack: never a candidate
    real_reads = session_fill._read_records

    def racing(path):
        if path == gone:
            path.unlink()
        return real_reads(path)

    monkeypatch.setattr(session_fill, "_read_records", racing)
    assert session_fill.peer_fill(_request(tmp_path)).unknown == session_fill.NO_RECORD
