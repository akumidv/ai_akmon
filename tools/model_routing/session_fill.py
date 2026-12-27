"""The fill of a peer's context, read from that peer's harness record (C256, ADR 0034/D23).

This module finds the record and reads the fill; it knows nothing of assignments' states or advice
— ``route.care`` owns those. The record is the peer's session file of the project whose own tool
call holds the assignment's acknowledgement (the head's own record holds it too, so the calling
session is never a candidate); the fill is the newest of the session's last model call and its
last compaction, a compaction's number marked as an estimate. A line that is not JSON, is torn or
is not UTF-8 is passed over; a file that vanishes or cannot be read is not a candidate. Nothing
here raises to the user because a harness wrote something odd. Standard library only.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import routing

from common import transcripts

#: The unknown-fill reasons; each has its own text in ``route.json``. ``NO_ASSIGNMENT`` is the one
#: ``route`` raises itself, when the peer has no delivered assignment to read a record from.
NO_READER = "no_reader"
NO_ASSIGNMENT = "no_assignment"
NO_RECORD = "no_record"
MANY_RECORDS = "many_records"
NO_FILL = "no_fill"

#: How a record is laid out; which harness writes which is data (``record_layouts`` in ``route.json``).
_MESSAGES = "messages"
_ROLLOUT = "rollout"
_CHATS = "chats"
_TOOL_CALL_PAYLOADS = ("function_call", "custom_tool_call")


@dataclass(frozen=True, kw_only=True)
class Fill:
    """What the record says: the fill and window (``None`` when unknown), an estimate's mark, and the unknown's code."""

    tokens: int | None
    window: int | None
    estimated: bool
    unknown: str


@dataclass(frozen=True)
class FillRequest:
    """What :func:`peer_fill` is asked: the record's layout, the project, the record's bound and the ways home."""

    layout: str
    root: Path
    since: datetime | None
    acks: tuple[str, ...]
    session_id: str
    claude_home: Path | None = None
    codex_home: Path | None = None
    qwen_home: Path | None = None


def peer_fill(request: FillRequest) -> Fill:
    """The fill of one peer's context, or the code of why it is unknown.

    The candidates are the peer's harness's main-thread session files of the project, changed since
    ``request.since``; the record is the one whose model wrote the acknowledgement, and neither no
    match nor more than one match is a fill. A layout without a reader is unknown too.
    """
    sessions = _READERS.get(request.layout)
    if sessions is None:
        return Fill(tokens=None, window=None, estimated=False, unknown=NO_READER)
    matches: list[Sequence[dict]] = []
    for item in sessions(request):
        if item.session_id == request.session_id:
            continue
        try:
            records = _read_records(item.path)
        except OSError:
            continue
        if _holds_ack(records, request.layout, request.acks):
            matches.append(records)
    if not matches:
        return Fill(tokens=None, window=None, estimated=False, unknown=NO_RECORD)
    if len(matches) > 1:
        return Fill(tokens=None, window=None, estimated=False, unknown=MANY_RECORDS)
    return _read_fill(matches[0], request.layout)


# --------------------------------------------------------------------------------------
# which record it is
# --------------------------------------------------------------------------------------


def _claude_sessions(request: FillRequest) -> list[transcripts.SessionFile]:
    return transcripts.claude_sessions(request.root, request.claude_home, request.since)


def _codex_sessions(request: FillRequest) -> list[transcripts.SessionFile]:
    return transcripts.codex_sessions(request.root, request.codex_home, request.since)


def _qwen_sessions(request: FillRequest) -> list[transcripts.SessionFile]:
    return transcripts.qwen_sessions(request.root, request.qwen_home, request.since)


_READERS: dict[str, Callable[[FillRequest], list[transcripts.SessionFile]]] = {
    _MESSAGES: _claude_sessions,
    _ROLLOUT: _codex_sessions,
    _CHATS: _qwen_sessions,
}


def _read_records(path: Path) -> list[dict]:
    """The JSON records of one session file; a line that is not JSON, is torn or is not UTF-8 is passed over.

    Raises:
        OSError: the file is gone or cannot be read — the caller leaves it out, it is not a candidate.
    """
    records: list[dict] = []
    for raw in path.read_bytes().split(b"\n"):
        try:
            record = json.loads(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            # JSONDecodeError and UnicodeDecodeError are ValueError; a digit run past the
            # interpreter's limit and a nesting past its recursion limit are too.
            continue
        if isinstance(record, dict):
            records.append(record)
    return records


def _holds_ack(records: Sequence[dict], layout: str, acks: tuple[str, ...]) -> bool:
    """Whether a tool call of the model's own holds the acknowledgement, in any of its argument strings."""
    return any(_record_holds_ack(record, layout, acks) for record in records)


def _record_holds_ack(record: dict, layout: str, acks: tuple[str, ...]) -> bool:
    if layout == _ROLLOUT:
        return _codex_call_holds_ack(record, acks)
    if record.get("type") != "assistant":
        return False
    message = record.get("message")
    if not isinstance(message, dict):
        return False
    if layout == _MESSAGES:
        return _claude_call_holds_ack(record, message, acks)
    return _qwen_call_holds_ack(message, acks)


def _claude_call_holds_ack(record: dict, message: dict, acks: tuple[str, ...]) -> bool:
    """A Claude ``tool_use`` block's ``input``, its strings holding the acknowledgement."""
    if record.get("isSidechain"):
        return False
    content = message.get("content")
    if not isinstance(content, list):
        return False
    return any(
        isinstance(block, dict) and block.get("type") == "tool_use" and _holds_text(block.get("input"), acks)
        for block in content
    )


def _qwen_call_holds_ack(message: dict, acks: tuple[str, ...]) -> bool:
    """A Qwen ``functionCall`` block's ``args``, its strings holding the acknowledgement."""
    parts = message.get("parts")
    if not isinstance(parts, list):
        return False
    return any(
        isinstance(block, dict)
        and isinstance(block.get("functionCall"), dict)
        and _holds_text(block["functionCall"].get("args"), acks)
        for block in parts
    )


def _codex_call_holds_ack(record: dict, acks: tuple[str, ...]) -> bool:
    """A Codex tool call: a ``function_call``'s ``arguments`` or a ``custom_tool_call``'s ``input``, as raw text."""
    payload = record.get("payload")
    if not isinstance(payload, dict) or payload.get("type") not in _TOOL_CALL_PAYLOADS:
        return False
    return any(
        isinstance(payload.get(key), str) and any(ack in payload[key] for ack in acks) for key in ("arguments", "input")
    )


def _holds_text(value: object, acks: tuple[str, ...]) -> bool:
    """Whether any string of a JSON value holds an acknowledgement; the walk is iterative, arguments can be deep."""
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            if any(ack in item for ack in acks):
                return True
        elif isinstance(item, dict):
            stack.extend(item.values())
        elif isinstance(item, list):
            stack.extend(item)
    return False


# --------------------------------------------------------------------------------------
# the fill, from the newest of the model call and the compaction
# --------------------------------------------------------------------------------------


@dataclass(frozen=True, kw_only=True)
class _Source:
    """One record the fill can be read from: its position, its number (``None`` when it names none), its window."""

    position: int
    tokens: int | None
    window: int | None
    estimated: bool


def _read_fill(records: Sequence[dict], layout: str) -> Fill:
    """The fill of one matching record: the newest of its last model call and its last compaction."""
    model: _Source | None = None
    compact: _Source | None = None
    for position, record in enumerate(records):
        kind, source = _fill_of(record, layout, position, model)
        if kind == "model":
            model = source
        elif kind == "compact":
            compact = source
    if layout == _ROLLOUT:
        # A codex compaction names no number: with no model call after it, the fill is unknown.
        if model is None or (compact is not None and compact.position > model.position):
            return _unknown(NO_FILL)
        return Fill(tokens=model.tokens, window=model.window, estimated=False, unknown="")
    numbered = [source for source in (model, compact) if source is not None and source.tokens is not None]
    if not numbered:
        return _unknown(NO_FILL)
    best = max(numbered, key=lambda source: source.position)
    return Fill(tokens=best.tokens, window=best.window, estimated=best.estimated, unknown="")


def _unknown(code: str) -> Fill:
    """An unknown fill carrying the code."""
    return Fill(tokens=None, window=None, estimated=False, unknown=code)


def _fill_of(record: dict, layout: str, position: int, model: _Source | None) -> tuple[str, _Source | None]:
    """What one record is for the fill: ``("model"|"compact", source)``, or ``("", None)`` when it is neither."""
    if layout == _ROLLOUT:
        return _codex_fill_of(record, position)
    if record.get("type") == "system":
        return _session_compaction_of(record, layout, position, model)
    if record.get("type") != "assistant" or (layout == _MESSAGES and record.get("isSidechain")):
        return "", None
    if layout == _MESSAGES:
        return _claude_call_of(record, position)
    return _qwen_call_of(record, position)


def _claude_call_of(record: dict, position: int) -> tuple[str, _Source | None]:
    """A Claude main-chain assistant turn: the fill is ``context_fill`` of ``message.usage``, no window.

    A synthetic record — the API-error entry whose ``message.model`` is ``"<synthetic>"`` — is not a
    model call, read as ``routing.last_main_turn`` reads it.
    """
    message = record.get("message")
    if not isinstance(message, dict):
        return "", None
    model = message.get("model")
    if not isinstance(model, str) or not model or model.startswith("<"):
        return "", None
    tokens = routing.context_fill(message.get("usage"))
    if tokens is None:
        return "", None
    return "model", _Source(position=position, tokens=tokens, window=None, estimated=False)


def _qwen_call_of(record: dict, position: int) -> tuple[str, _Source | None]:
    """A Qwen assistant turn: ``usageMetadata.promptTokenCount``, the window ``contextWindowSize`` beside it."""
    metadata = record.get("usageMetadata")
    tokens = _count(metadata.get("promptTokenCount") if isinstance(metadata, dict) else None)
    if tokens is None:
        return "", None
    return "model", _Source(
        position=position, tokens=tokens, window=_window(record.get("contextWindowSize")), estimated=False
    )


def _codex_fill_of(record: dict, position: int) -> tuple[str, _Source | None]:
    """A Codex ``token_count`` gives the fill and the window; a ``context_compacted`` gives the position only."""
    payload = record.get("payload")
    if not isinstance(payload, dict):
        return "", None
    kind = payload.get("type")
    if kind == "context_compacted":
        return "compact", _Source(position=position, tokens=None, window=None, estimated=True)
    if kind != "token_count":
        return "", None
    info = payload.get("info")
    info = info if isinstance(info, dict) else {}
    usage = info.get("last_token_usage")
    tokens = _count(usage.get("input_tokens") if isinstance(usage, dict) else None)
    if tokens is None:
        return "", None
    return "model", _Source(
        position=position, tokens=tokens, window=_window(info.get("model_context_window")), estimated=False
    )


def _session_compaction_of(
    record: dict, layout: str, position: int, model: _Source | None
) -> tuple[str, _Source | None]:
    """The compaction record of a Claude or a Qwen session; a malformed number makes it no compaction."""
    subtype = record.get("subtype")
    if layout == _MESSAGES and subtype == "compact_boundary":
        metadata = record.get("compactMetadata")
        tokens = _count(metadata.get("postTokens") if isinstance(metadata, dict) else None)
        if tokens is None:
            return "", None
        return "compact", _Source(position=position, tokens=tokens, window=None, estimated=True)
    if layout == _CHATS and subtype == "chat_compression":
        payload = record.get("systemPayload")
        info = payload.get("info") if isinstance(payload, dict) else None
        tokens = _count(info.get("newTokenCount") if isinstance(info, dict) else None)
        if tokens is None:
            return "", None
        # The window is that of the last model call before the compaction; with none before it, absent.
        return "compact", _Source(
            position=position, tokens=tokens, window=model.window if model is not None else None, estimated=True
        )
    return "", None


#: The last integer a double spells exactly; a number past it is malformed, however it is written.
_SAFE_INT_MAX = 9007199254740991


def _count(value: object) -> int | None:
    """A number with no fractional part, from 0 to the safe bound, however it is written; a bool is not a number."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    if isinstance(value, float):
        if not value.is_integer():
            return None
        value = int(value)
    if not 0 <= value <= _SAFE_INT_MAX:
        return None
    return value


def _window(value: object) -> int | None:
    """The window: a count from 1 up; 0 is a malformed window, an absent one."""
    count = _count(value)
    return count if count is not None and count >= 1 else None
