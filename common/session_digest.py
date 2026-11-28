"""The session digest: what a recorded session spent in attention, wall time and tokens (A91.2, P0 of dev-efficiency).

Nothing in the development-efficiency packages is relied on until akmon's own sessions show the cost it
removes. This module reads one recorded session — a Claude Code transcript with its subagent transcripts, or
a Codex rollout — and counts, per session: compactions, owner interrupts, owner messages (and, by a
heuristic classifier, those that relay a prompt or ask for status), test runs with their wall time, ``git
stash`` and revert commands, and delegate calls with model, duration, nested waits, tokens, the cost at the
tier's price and the delegate's starting context — the inputs of the break-even. :func:`measurement_rows`
turns a set of digests into ``meta/MEASUREMENTS.md`` rows that carry the command and the roots that
reproduce them.

The session files are found by ``common/transcripts.py``; the patterns, the classifier's substrings, the
price table and the row texts are ``session_digest.json``'s. Pure counting takes already-read lines; only
:func:`digest_session` touches the filesystem. A missing or unreadable subagent transcript leaves that
delegate's context, nested waits and cost unmeasured, never the digest failed. The JavaScript twin is
``js/common/session_digest.mjs``; the integer rounding below is spelled to give the same text there.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from common import jsondata
from common.transcripts import CLAUDE, CODEX, SessionFile

_TOKENS_PER_MILLION = 1_000_000
_MILLIS_PER_SECOND = 1000
_ROUNDING_HALF = 0.5
_CENTS = 100
_ID_TAG = re.compile(r"<tool-use-id>([^<]*)</tool-use-id>")
_STATUS_TAG = re.compile(r"<status>([^<]*)</status>")
_TOKENS_TAG = re.compile(r"<subagent_tokens>([0-9]+)</subagent_tokens>")
_DURATION_TAG = re.compile(r"<duration_ms>([0-9]+)</duration_ms>")
_CODEX_COMMAND = re.compile(r'cmd\s*:\s*("(?:[^"\\]|\\.)*")')
_DIGITS = re.compile(r"[0-9]+")
_NOTIFICATION = "<task-notification>"
_CACHE_SPLIT = ("ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens")


@dataclass(frozen=True)
class Price:
    """The price of one model, in USD per million tokens.

    ``cache_write`` is the 5-minute cache write, ``cache_write_1h`` the 1-hour one. ``long_prompt`` is the
    tier a request falls into when its prompt (input, cache read and cache write tokens) exceeds
    ``long_prompt_above`` tokens; a model with one price at every length carries neither.
    """

    input: float
    output: float
    cache_read: float
    cache_write: float
    cache_write_1h: float
    long_prompt_above: int = 0
    long_prompt: Price | None = None


@dataclass(frozen=True)
class OwnerRules:
    """How an owner message is told from a record the harness wrote: prefixes, and the classifier's substrings."""

    skip_prefixes: tuple[str, ...]
    interrupt_prefix: str
    relay_markers: tuple[str, ...]
    status_markers: tuple[str, ...]
    status_max_chars: int


@dataclass(frozen=True)
class ClaudeRules:
    """The record and tool names of a Claude Code transcript the digest reads."""

    compaction_subtype: str
    shell_tools: tuple[str, ...]
    delegate_tools: tuple[str, ...]
    wait_tools: tuple[str, ...]
    notification_record: str


@dataclass(frozen=True)
class CodexRules:
    """The function and tool names of a Codex rollout the digest reads."""

    shell_functions: tuple[str, ...]
    script_tools: tuple[str, ...]
    delegate_functions: tuple[str, ...]
    owner_skip_prefixes: tuple[str, ...]
    interrupt_reason: str


@dataclass(frozen=True)
class Rules:
    """Everything the counting reads from ``session_digest.json``, patterns compiled."""

    segment_split: re.Pattern[str]
    test: tuple[re.Pattern[str], ...]
    stash: tuple[re.Pattern[str], ...]
    revert: tuple[re.Pattern[str], ...]
    wait_command: tuple[re.Pattern[str], ...]
    owner: OwnerRules
    claude: ClaudeRules
    codex: CodexRules
    prices: Mapping[str, Price]
    texts: Mapping[str, str]


@dataclass(frozen=True)
class DelegateCall:
    """One delegate call. A figure the harness did not record, or that was not finished, is ``0``.

    ``finished`` tells a completed call from a launched one; ``priced`` that the model has a row in the
    price table and a transcript gave its usage, so ``cost_usd`` is a measure and not a zero.
    """

    subagent: str
    model: str
    finished: bool
    duration_ms: int
    tokens: int
    nested_waits: int
    start_context: int
    cost_usd: float
    priced: bool


@dataclass(frozen=True)
class SessionDigest:
    """What one recorded session counted to; ``test_timed`` is how many test runs had a wall time."""

    kind: str
    session_id: str
    version: str
    compactions: int
    interrupts: int
    owner_messages: int
    relayed: int
    status_asks: int
    test_runs: int
    test_timed: int
    test_wall_ms: int
    test_longest_ms: int
    stash_commands: int
    revert_commands: int
    delegates: tuple[DelegateCall, ...]


@dataclass(frozen=True)
class Reproduction:
    """What lets a reader take the same rows again: the command, the roots it read, and the time bound."""

    command: str
    roots: str
    since: str | None


def _patterns(texts: Iterable[str]) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(text) for text in texts)


def read_rules() -> Rules:
    """The digest's data file beside this module, compiled."""
    data = jsondata.read(Path(__file__).parent / "session_digest.json")
    patterns, owner, claude, codex = data["patterns"], data["owner"], data["claude"], data["codex"]
    return Rules(
        segment_split=re.compile(data["segment_split"]),
        test=_patterns(patterns["test"]),
        stash=_patterns(patterns["stash"]),
        revert=_patterns(patterns["revert"]),
        wait_command=_patterns(patterns["wait_command"]),
        owner=OwnerRules(
            tuple(owner["skip_prefixes"]),
            owner["interrupt_prefix"],
            tuple(owner["relay_markers"]),
            tuple(owner["status_markers"]),
            owner["status_max_chars"],
        ),
        claude=ClaudeRules(
            claude["compaction_subtype"],
            tuple(claude["shell_tools"]),
            tuple(claude["delegate_tools"]),
            tuple(claude["wait_tools"]),
            claude["notification_record"],
        ),
        codex=CodexRules(
            tuple(codex["shell_functions"]),
            tuple(codex["script_tools"]),
            tuple(codex["delegate_functions"]),
            tuple(codex["owner_skip_prefixes"]),
            codex["interrupt_reason"],
        ),
        prices={name: _price_from(row) for name, row in data["prices"]["models"].items()},
        texts=data["rows"],
    )


def _json_records(lines: Iterable[str]) -> Iterator[dict[str, Any]]:
    """The lines that are JSON objects; blank, unparseable and non-object lines are passed over."""
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(record, dict):
            yield record


def _millis(stamp: object) -> int | None:
    """The epoch milliseconds of an ISO ``stamp`` the harness wrote, ``None`` when it is not one."""
    if not isinstance(stamp, str):
        return None
    try:
        moment = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None
    return round(moment.timestamp() * _MILLIS_PER_SECOND)


def _items(record: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The content items of a record's ``message`` that are objects; a string content has none."""
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return [item for item in content if isinstance(item, dict)] if isinstance(content, list) else []


def _matches(patterns: Sequence[re.Pattern[str]], command: str, rules: Rules) -> bool:
    """Whether any segment of ``command`` (split at ``&&``, ``||``, ``;``, ``|``, newline) starts as a pattern says."""
    segments = (segment.strip() for segment in rules.segment_split.split(command))
    return any(pattern.match(segment) for segment in segments for pattern in patterns)


def _price_from(row: Mapping[str, Any]) -> Price:
    """A :class:`Price` from a ``session_digest.json`` price row, with its long-prompt tier when it has one."""
    fields = {key: value for key, value in row.items() if key != "long_prompt"}
    tier = row.get("long_prompt")
    return Price(**fields, long_prompt=_price_from(tier) if tier is not None else None)


def _price_of(model: str, rules: Rules) -> Price | None:
    """The price row of the longest declared model prefix of ``model``; ``None`` for a model not declared."""
    named = [name for name in rules.prices if model.startswith(name)]
    return rules.prices[max(named, key=len)] if named else None


def _cost_usd(usage: Mapping[str, Any], price: Price) -> float:
    """What ``usage`` (a message's ``usage`` object) cost at ``price``, one request priced on its own.

    A cache write is priced by the ``usage.cache_creation`` split into 5-minute and 1-hour tokens; a usage
    without the split prices ``cache_creation_input_tokens`` at the 5-minute rate.
    """

    def tokens(source: Mapping[str, Any], key: str) -> int:
        value = source.get(key)
        return value if isinstance(value, int) else 0

    creation = usage.get("cache_creation")
    if isinstance(creation, dict) and any(isinstance(creation.get(key), int) for key in _CACHE_SPLIT):
        write_5m, write_1h = (tokens(creation, key) for key in _CACHE_SPLIT)
    else:
        write_5m, write_1h = tokens(usage, "cache_creation_input_tokens"), 0
    prompt = tokens(usage, "input_tokens") + tokens(usage, "cache_read_input_tokens") + write_5m + write_1h
    if price.long_prompt is not None and prompt > price.long_prompt_above:
        price = price.long_prompt
    scaled = (
        tokens(usage, "input_tokens") * price.input
        + tokens(usage, "output_tokens") * price.output
        + tokens(usage, "cache_read_input_tokens") * price.cache_read
        + write_5m * price.cache_write
        + write_1h * price.cache_write_1h
    )
    return scaled / _TOKENS_PER_MILLION


@dataclass(frozen=True)
class _SubagentFacts:
    model: str
    start_context: int
    cost_usd: float
    priced: bool
    nested_waits: int


def _subagent_facts(lines: Iterable[str], rules: Rules) -> _SubagentFacts:
    """The model, starting context, cost and nested waits of one subagent transcript.

    The starting context is the first assistant message's input, cache read and cache creation tokens. A
    message the harness wrote as several records (one per content block) counts once, by its last usage.
    """
    usage_by_message: dict[str, tuple[str, Mapping[str, Any]]] = {}
    first: Mapping[str, Any] | None = None
    first_model = "-"
    waits = 0
    for record in _json_records(lines):
        message = record.get("message") if isinstance(record.get("message"), dict) else {}
        if record.get("type") != "assistant" or not isinstance(message, dict):
            continue
        usage = message.get("usage")
        model = message.get("model") if isinstance(message.get("model"), str) else "-"
        if isinstance(usage, dict):
            if first is None:
                first, first_model = usage, model
            usage_by_message[str(message.get("id") or record.get("uuid"))] = (model, usage)
        for item in _items(record):
            waits += _is_wait(item, rules)
    cost, priced = 0.0, bool(usage_by_message)
    for model, usage in usage_by_message.values():
        price = _price_of(model, rules)
        priced = priced and price is not None
        cost += _cost_usd(usage, price) if price is not None else 0.0
    return _SubagentFacts(first_model, _context_tokens(first), cost if priced else 0.0, priced, waits)


def _context_tokens(usage: Mapping[str, Any] | None) -> int:
    if usage is None:
        return 0
    keys = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
    return sum(usage[key] for key in keys if isinstance(usage.get(key), int))


def _is_wait(item: Mapping[str, Any], rules: Rules) -> bool:
    """Whether a content item is a tool call that waits: a wait tool, or a shell ``sleep``/``until``/``while``."""
    if item.get("type") != "tool_use":
        return False
    name, tool_input = item.get("name"), item.get("input")
    if name in rules.claude.wait_tools:
        return True
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    return (
        name in rules.claude.shell_tools and isinstance(command, str) and _matches(rules.wait_command, command, rules)
    )


@dataclass
class _Launch:
    """A delegate call as the main transcript shows it, completed as its facts arrive."""

    subagent: str
    model: str = "-"
    agent_id: str = ""
    finished: bool = False
    duration_ms: int = 0
    tokens: int = 0


class _ClaudeScan:
    """One pass over a Claude Code transcript's records; ``subagent_lines`` returns an agent's lines, ``[]`` if none."""

    def __init__(self, rules: Rules, subagent_lines: Callable[[str], Sequence[str]]) -> None:
        self.rules = rules
        self.subagent_lines = subagent_lines
        self.version = ""
        self.compactions = 0
        self.interrupts = 0
        self.owner_messages = 0
        self.relayed = 0
        self.status_asks = 0
        self.stash = 0
        self.revert = 0
        self.test_runs = 0
        self.test_durations: list[int] = []
        self.pending_tests: dict[str, int | None] = {}
        self.launches: dict[str, _Launch] = {}

    def feed(self, record: Mapping[str, Any]) -> None:
        """Count one record."""
        stamp = _millis(record.get("timestamp"))
        version = record.get("version")
        if not self.version and isinstance(version, str):
            self.version = version
        kind = record.get("type")
        if kind == "system" and record.get("subtype") == self.rules.claude.compaction_subtype:
            self.compactions += 1
        elif kind == self.rules.claude.notification_record:
            self._notification(record.get("content"))
        elif kind == "assistant":
            for item in _items(record):
                self._tool_use(item, stamp)
        elif kind == "user" and not record.get("isSidechain"):
            self._user(record, stamp)

    def _tool_use(self, item: Mapping[str, Any], stamp: int | None) -> None:
        if item.get("type") != "tool_use":
            return
        name, tool_input, call_id = item.get("name"), item.get("input"), str(item.get("id"))
        tool_input = tool_input if isinstance(tool_input, dict) else {}
        command = tool_input.get("command")
        if name in self.rules.claude.shell_tools and isinstance(command, str):
            self._command(command, call_id, stamp)
        elif name in self.rules.claude.delegate_tools:
            model = tool_input.get("model")
            self.launches[call_id] = _Launch(
                str(tool_input.get("subagent_type") or "-"), model if isinstance(model, str) else "-"
            )

    def _command(self, command: str, call_id: str, stamp: int | None) -> None:
        self.stash += _matches(self.rules.stash, command, self.rules)
        self.revert += _matches(self.rules.revert, command, self.rules)
        if _matches(self.rules.test, command, self.rules):
            self.test_runs += 1
            self.pending_tests[call_id] = stamp

    def _user(self, record: Mapping[str, Any], stamp: int | None) -> None:
        message = record.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, str):
            self._owner_text(content, record)
            return
        items = _items(record)
        for item in items:
            if item.get("type") == "tool_result":
                self._tool_result(item, record.get("toolUseResult"), stamp)
        if not any(item.get("type") == "tool_result" for item in items):
            texts = [str(item.get("text")) for item in items if item.get("type") == "text"]
            if texts:
                self._owner_text("\n".join(texts), record)

    def _owner_text(self, text: str, record: Mapping[str, Any]) -> None:
        owner = self.rules.owner
        if text.startswith(owner.interrupt_prefix):
            self.interrupts += 1
        elif not record.get("isMeta") and not text.startswith(owner.skip_prefixes):
            self.owner_messages += 1
            relayed, asked = _classify(text, owner)
            self.relayed += relayed
            self.status_asks += asked

    def _tool_result(self, item: Mapping[str, Any], result: object, stamp: int | None) -> None:
        call_id = str(item.get("tool_use_id"))
        if call_id in self.pending_tests:
            started = self.pending_tests.pop(call_id)
            if started is not None and stamp is not None and stamp >= started:
                self.test_durations.append(stamp - started)
        launch = self.launches.get(call_id)
        if launch is None or not isinstance(result, dict):
            return
        launch.agent_id = str(result.get("agentId") or "")
        resolved = result.get("resolvedModel")
        launch.model = resolved if isinstance(resolved, str) else launch.model
        duration, tokens = result.get("totalDurationMs"), result.get("totalTokens")
        if result.get("status") == "completed" and isinstance(duration, int) and isinstance(tokens, int):
            launch.finished, launch.duration_ms, launch.tokens = True, duration, tokens

    def _notification(self, content: object) -> None:
        if not isinstance(content, str) or _NOTIFICATION not in content:
            return
        ids, tokens, duration = _ID_TAG.search(content), _TOKENS_TAG.search(content), _DURATION_TAG.search(content)
        launch = self.launches.get(ids.group(1)) if ids else None
        if launch is not None and tokens and duration:
            launch.finished, launch.tokens, launch.duration_ms = True, int(tokens.group(1)), int(duration.group(1))

    def result(self, session_id: str) -> SessionDigest:
        """The digest of what was fed."""
        delegates = tuple(self._delegate(launch) for launch in self.launches.values())
        return SessionDigest(
            CLAUDE,
            session_id,
            self.version,
            self.compactions,
            self.interrupts,
            self.owner_messages,
            self.relayed,
            self.status_asks,
            self.test_runs,
            len(self.test_durations),
            sum(self.test_durations),
            max(self.test_durations, default=0),
            self.stash,
            self.revert,
            delegates,
        )

    def _delegate(self, launch: _Launch) -> DelegateCall:
        lines = self.subagent_lines(launch.agent_id) if launch.agent_id else []
        facts = _subagent_facts(lines, self.rules) if lines else None
        model = launch.model if launch.model != "-" or facts is None else facts.model
        return DelegateCall(
            launch.subagent,
            model,
            launch.finished,
            launch.duration_ms,
            launch.tokens,
            facts.nested_waits if facts else 0,
            facts.start_context if facts else 0,
            facts.cost_usd if facts else 0.0,
            facts.priced if facts else False,
        )


def _classify(text: str, owner: OwnerRules) -> tuple[int, int]:
    """``(relays a prompt, asks for status)`` as 0 or 1 each — a substring heuristic, never a measure of intent."""
    lowered = text.lower()
    relays = any(marker in lowered for marker in owner.relay_markers)
    asks = not relays and len(text) <= owner.status_max_chars and any(m in lowered for m in owner.status_markers)
    return int(relays), int(asks)


def digest_claude_lines(
    lines: Iterable[str], rules: Rules, subagent_lines: Callable[[str], Sequence[str]], session_id: str = ""
) -> SessionDigest:
    """Count a Claude Code transcript; ``subagent_lines(agent_id)`` hands back one subagent's lines (``[]`` if none)."""
    scan = _ClaudeScan(rules, subagent_lines)
    for record in _json_records(lines):
        scan.feed(record)
    return scan.result(session_id)


def _codex_text(payload: Mapping[str, Any]) -> str:
    content = payload.get("content")
    parts = content if isinstance(content, list) else []
    return "\n".join(
        str(part.get("text")) for part in parts if isinstance(part, dict) and part.get("type") == "input_text"
    )


def _codex_commands(payload: Mapping[str, Any], rules: Rules) -> list[str]:
    """The shell commands of one Codex call: a function's ``cmd``/``command``, or a script's ``cmd:"…"`` literals."""
    codex = rules.codex
    if payload.get("type") == "function_call" and payload.get("name") in codex.shell_functions:
        try:
            arguments = json.loads(str(payload.get("arguments")))
        except json.JSONDecodeError:
            return []
        command = arguments.get("cmd", arguments.get("command")) if isinstance(arguments, dict) else None
        if isinstance(command, list):
            command = " ".join(str(part) for part in command)
        return [command] if isinstance(command, str) else []
    if payload.get("type") == "custom_tool_call" and payload.get("name") in codex.script_tools:
        found: list[str] = []
        for literal in _CODEX_COMMAND.findall(str(payload.get("input"))):
            try:
                found.append(json.loads(literal))
            except json.JSONDecodeError:
                continue
        return found
    return []


def digest_codex_lines(lines: Iterable[str], rules: Rules, session_id: str = "") -> SessionDigest:
    """Count a Codex rollout. It records no wall time per command and no delegate figures: those stay ``0``."""
    codex, owner = rules.codex, rules.owner
    version, compactions, interrupts, messages, relayed, asked = "", 0, 0, 0, 0, 0
    stash, revert, tests = 0, 0, 0
    delegates: list[DelegateCall] = []
    for record in _json_records(lines):
        payload = record.get("payload") if isinstance(record.get("payload"), dict) else {}
        kind, inner = record.get("type"), payload.get("type")
        if kind == "session_meta" and isinstance(payload.get("cli_version"), str):
            version = payload["cli_version"]
        elif kind == "compacted":
            compactions += 1
        elif inner == "turn_aborted" and payload.get("reason") == codex.interrupt_reason:
            interrupts += 1
        elif kind == "response_item" and inner == "message" and payload.get("role") == "user":
            text = _codex_text(payload)
            if text and not text.startswith(codex.owner_skip_prefixes):
                messages += 1
                one, two = _classify(text, owner)
                relayed, asked = relayed + one, asked + two
        elif kind == "response_item" and inner == "function_call" and payload.get("name") in codex.delegate_functions:
            delegates.append(_codex_delegate(payload))
        for command in _codex_commands(payload, rules):
            stash += _matches(rules.stash, command, rules)
            revert += _matches(rules.revert, command, rules)
            tests += _matches(rules.test, command, rules)
    return SessionDigest(
        CODEX,
        session_id,
        version,
        compactions,
        interrupts,
        messages,
        relayed,
        asked,
        tests,
        0,
        0,
        0,
        stash,
        revert,
        tuple(delegates),
    )


def _codex_delegate(payload: Mapping[str, Any]) -> DelegateCall:
    """A delegate call as a Codex rollout shows it: the agent type, and nothing measured."""
    return DelegateCall(_codex_agent(payload), "-", False, 0, 0, 0, 0, 0.0, False)  # noqa: FBT003 — the dataclass's own fields


def _codex_agent(payload: Mapping[str, Any]) -> str:
    try:
        arguments = json.loads(str(payload.get("arguments")))
    except json.JSONDecodeError:
        return "-"
    agent = arguments.get("agent_type") if isinstance(arguments, dict) else None
    return agent if isinstance(agent, str) and agent else "-"


def _read_lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8", errors="replace").splitlines()


def _claude_subagent_lines(session: SessionFile) -> Callable[[str], Sequence[str]]:
    """A reader of this session's ``<session-id>/subagents/agent-<id>.jsonl`` transcripts (``[]`` for a missing one)."""
    directory = session.path.parent / session.session_id / "subagents"

    def lines(agent_id: str) -> Sequence[str]:
        path = directory / f"agent-{agent_id}.jsonl"
        try:
            return _read_lines(path)
        except OSError:
            return []

    return lines


def digest_session(session: SessionFile, rules: Rules) -> SessionDigest:
    """Read and count one recorded session.

    Raises:
        OSError: the session file cannot be read.
    """
    lines = _read_lines(session.path)
    if session.kind == CODEX:
        return digest_codex_lines(lines, rules, session.session_id)
    return digest_claude_lines(lines, rules, _claude_subagent_lines(session), session.session_id)


def _half_up(value: float) -> int:
    """``value`` rounded to the nearest integer, halves up — spelled so both twins give the same."""
    return int(value + _ROUNDING_HALF)


def _seconds(milliseconds: int) -> str:
    tenths = _half_up(milliseconds / 100)
    return f"{tenths // 10}.{tenths % 10}"


def _dollars(amount: float) -> str:
    cents = _half_up(amount * _CENTS)
    return f"{cents // _CENTS}.{cents % _CENTS:02d}"


def _median(values: Sequence[int]) -> int:
    ordered = sorted(values)
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) // 2


def _models_text(calls: Sequence[DelegateCall]) -> str:
    counts: dict[str, int] = {}
    for call in calls:
        counts[call.model] = counts.get(call.model, 0) + 1
    return ", ".join(f"{model} x{counts[model]}" for model in sorted(counts))


def _delegate_values(digests: Sequence[SessionDigest], rules: Rules) -> dict[str, str]:
    calls = [call for digest in digests for call in digest.delegates]
    finished = [call for call in calls if call.finished]
    contexts = [call.start_context for call in calls if call.start_context]
    unpriced = sum(1 for call in calls if not call.priced)
    none = rules.texts["none"]
    return {
        "total": str(len(calls)),
        "finished": str(len(finished)),
        "models": _models_text(calls) or none,
        "duration": _seconds(sum(call.duration_ms for call in finished)),
        "waits": str(sum(call.nested_waits for call in calls)),
        "tokens": str(sum(call.tokens for call in finished)),
        "cost": _dollars(sum(call.cost_usd for call in calls if call.priced)),
        "unpriced": f"{unpriced} calls unpriced: no transcript usage or no price row" if unpriced else "all priced",
        "context_median": str(_median(contexts)) if contexts else none,
        "context_min": str(min(contexts)) if contexts else none,
        "context_max": str(max(contexts)) if contexts else none,
        "context_calls": str(len(contexts)),
    }


def _facts(digests: Sequence[SessionDigest], rules: Rules) -> list[str]:
    """The ``fact`` text of each row, filled from the digests; the order is the order of the rows."""
    texts, sessions = rules.texts, str(len(digests))

    def count(field: Callable[[SessionDigest], int]) -> dict[str, str]:
        return {
            "total": str(sum(field(digest) for digest in digests)),
            "sessions": sessions,
            "with": str(sum(1 for digest in digests if field(digest))),
        }

    fill = jsondata.fill
    return [
        fill(texts["compactions"], count(lambda digest: digest.compactions)),
        fill(texts["interrupts"], count(lambda digest: digest.interrupts)),
        fill(
            texts["owner_messages"],
            {
                "total": str(sum(digest.owner_messages for digest in digests)),
                "relay": str(sum(digest.relayed for digest in digests)),
                "status": str(sum(digest.status_asks for digest in digests)),
            },
        ),
        fill(
            texts["test_runs"],
            {
                "total": str(sum(digest.test_runs for digest in digests)),
                "timed": str(sum(digest.test_timed for digest in digests)),
                "wall": _seconds(sum(digest.test_wall_ms for digest in digests)),
                "longest": _seconds(max((digest.test_longest_ms for digest in digests), default=0)),
            },
        ),
        fill(
            texts["stash_revert"],
            {
                "stash": str(sum(digest.stash_commands for digest in digests)),
                "revert": str(sum(digest.revert_commands for digest in digests)),
            },
        ),
        fill(texts["delegates"], _delegate_values(digests, rules)),
    ]


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in _DIGITS.findall(version))


def _harness(digests: Sequence[SessionDigest], rules: Rules) -> str:
    """The harness versions the sessions ran on, as one range per harness (oldest to newest)."""
    names = {CLAUDE: "Claude Code", CODEX: "codex-cli"}
    found: list[str] = []
    for kind, name in names.items():
        versions = sorted(
            {digest.version for digest in digests if digest.kind == kind and digest.version}, key=_version_key
        )
        if versions:
            span = versions[0] if len(versions) == 1 else rules.texts["version_span"]
            found.append(f"{name} {jsondata.fill(span, {'first': versions[0], 'last': versions[-1]})}")
    return ", ".join(found) if found else rules.texts["unknown_harness"]


def measurement_rows(
    digests: Sequence[SessionDigest], rules: Rules, reproduction: Reproduction, date: str
) -> list[str]:
    """One ``meta/MEASUREMENTS.md`` row per metric over ``digests``, ``M<n>`` left for the owner to number.

    Every row names the command and the roots that reproduce it and the time bound of the sessions, so the
    same numbers can be taken again after a package lands.
    """
    texts = rules.texts
    sessions = str(len(digests))
    scope = (
        jsondata.fill(texts["scope_since"], {"sessions": sessions, "since": reproduction.since})
        if reproduction.since
        else jsondata.fill(texts["scope_all"], {"sessions": sessions})
    )
    harness = _harness(digests, rules)
    return [
        jsondata.fill(
            texts["template"],
            {
                "fact": fact,
                "harness": harness,
                "date": date,
                "scope": scope,
                "command": reproduction.command,
                "roots": reproduction.roots,
            },
        )
        for fact in _facts(digests, rules)
    ]
