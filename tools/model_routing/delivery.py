"""Delivery: carry one line to one peer's endpoint over a ladder of channels (ADR 0034/D22, design §3.5).

The channels, their order, their bounds and the measurements that admit them are data
(``delivery.json``). An adapter gets an endpoint, a line and a bound and answers ``sent``,
``handed`` (the agent or the developer must act), ``deferred`` or ``unavailable`` with a reason.
This module knows nothing of briefs, reports, styles or who may receive work: that is
``route.py``'s. A terminal is typed into only between two turns; no forced send, key or interrupt is used.

Standard library only; argument lists only, never a shell. Nothing happens at import time.
"""

from __future__ import annotations

import dataclasses
import enum
import hashlib
import json
import shutil
import subprocess
import sys
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "park"))

import park

from common import jsondata

#: The last integer a double spells exactly; a count past it is no count.
_SAFE_INT_MAX = 9007199254740991


class Result(enum.StrEnum):
    """What one attempt on one channel came to."""

    SENT = "sent"
    HANDED = "handed"
    DEFERRED = "deferred"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class Endpoint:
    """Where a line can go: the peer's harness, the sender's, and the channels the peer has (empty: not)."""

    harness: str
    sender: str = ""
    native: str = ""
    terminal: str = ""
    inbox: str = ""


@dataclass(frozen=True)
class Attempt:
    """One channel's answer."""

    channel: str
    result: Result
    reason: str = ""


@dataclass(frozen=True)
class Ladder:
    """The channels an endpoint is offered, highest first, and the gaps: channels it has that are not offered."""

    channels: tuple[str, ...]
    gaps: tuple[str, ...]


@dataclass(frozen=True)
class Identity:
    """What tells a terminal's session from another one; an empty or zero field is one the wrapper did not say."""

    address: str = ""
    pid: int = 0
    created_ms: int = 0
    app: str = ""
    program: str = ""
    program_pid: int = 0
    cwd: str = ""

    def differs(self, other: Identity) -> bool:
        """Whether a field both sides know disagrees."""
        for field in dataclasses.fields(self):
            mine, theirs = getattr(self, field.name), getattr(other, field.name)
            if mine and theirs and mine != theirs:
                return True
        return False


Adapter = Callable[[Endpoint, str, float], Attempt]


def read_data() -> dict:
    """The ladder, the wrapper's argument lists and the texts (``delivery.json``), read on the call."""
    return jsondata.read(Path(__file__).parent / "delivery.json")


def _rung(channel: str, data: Mapping) -> Mapping:
    return next(rung for rung in data["rungs"] if rung["channel"] == channel)


def ladder(endpoint: Endpoint, data: Mapping) -> Ladder:
    """The channels ``endpoint`` is offered, in the ladder's order; the floor (no endpoint needed) is always one."""
    channels: list[str] = []
    gaps: list[str] = []
    for rung in data["rungs"]:
        channel = rung["channel"]
        if rung["endpoint"] and not getattr(endpoint, rung["endpoint"]):
            continue
        values = {"channel": channel, "harness": endpoint.harness, "senders": ", ".join(rung.get("senders", []))}
        if rung["needs_measurement"] and endpoint.harness not in rung["measured"]:
            gaps.append(jsondata.fill(data["texts"]["gap_unmeasured"], values))
        elif "senders" in rung and endpoint.sender not in rung["senders"]:
            gaps.append(jsondata.fill(data["texts"]["gap_sender"], values))
        else:
            channels.append(channel)
    return Ladder(tuple(channels), tuple(gaps))


def bound_of(channel: str, data: Mapping) -> float:
    """How long ``channel`` waits for an acknowledgement, in seconds."""
    return float(_rung(channel, data)["ack_bound_s"])


def remaining(channels: Sequence[str], first_tried: Mapping[str, float], now: float, data: Mapping) -> tuple[str, ...]:
    """``channels`` from the one a next send starts at.

    A channel first tried longer ago than its bound, with nothing to show, is exhausted, and so is
    every channel above it. The last channel is never dropped.
    """
    start = 0
    for index, channel in enumerate(channels):
        if channel in first_tried and now - first_tried[channel] > bound_of(channel, data):
            start = index + 1
    return tuple(channels[min(start, len(channels) - 1) :])


def deliver(
    endpoint: Endpoint, line: str, channels: Sequence[str], adapters: Mapping[str, Adapter], data: Mapping
) -> tuple[Attempt, ...]:
    """Try ``channels`` in order and stop at the first that is not ``unavailable``; return every attempt."""
    attempts: list[Attempt] = []
    for channel in channels:
        adapter = adapters.get(channel) or unavailable(channel, data["texts"]["no_adapter"])
        attempt = adapter(endpoint, line, float(_rung(channel, data)["call_bound_s"]))
        attempts.append(attempt)
        if attempt.result is not Result.UNAVAILABLE:
            break
    return tuple(attempts)


def unavailable(channel: str, reason: str) -> Adapter:
    """An adapter for a channel already known to be out: it answers ``unavailable`` with ``reason``."""

    def send(_endpoint: Endpoint, _line: str, _bound: float) -> Attempt:
        return Attempt(channel, Result.UNAVAILABLE, reason)

    return send


@dataclass(frozen=True)
class _Ran:
    returncode: int
    document: Mapping
    reason: str


def _session_state(document: Mapping) -> str:
    return str((document.get("status") or {}).get("state") or "")


class Wrapper:
    """The terminal wrapper (``hc``): send, look, start. Every option it is given comes from the data file."""

    def __init__(self, env: Mapping[str, str], data: Mapping) -> None:
        self.env = dict(env)
        self.data = data

    def _run(self, key: str, values: Mapping[str, str], bound: float, extra: Sequence[str] = ()) -> _Ran:
        """Run one wrapper command.

        Raises:
            FileNotFoundError: the wrapper is not on ``PATH``.
            subprocess.TimeoutExpired: no answer within ``bound``.
            OSError: it could not be started.
        """
        spec = self.data["wrapper"]
        program = shutil.which(spec["program"], path=self.env.get("PATH", ""))
        if program is None:
            raise FileNotFoundError(jsondata.fill(self.data["texts"]["wrapper_missing"], {"program": spec["program"]}))
        argv = [program, *(jsondata.fill(item, values) for item in spec[key]), *extra]
        done = subprocess.run(  # an argument list, no shell
            argv, env=self.env, capture_output=True, stdin=subprocess.DEVNULL, timeout=bound, check=False
        )
        out = done.stdout.decode("utf-8", errors="replace")
        err = done.stderr.decode("utf-8", errors="replace")
        document: Mapping = {}
        for text in (out, err):
            try:
                parsed = json.loads(text)
            except ValueError:
                continue
            if isinstance(parsed, Mapping):
                document = parsed
                break
        error = document.get("error")
        reason = str(error.get("message") or error.get("kind") or "") if isinstance(error, Mapping) else ""
        return _Ran(done.returncode, document, reason or err.strip() or f"exit {done.returncode}")

    def _failed(self, reason: str) -> str:
        values = {"program": self.data["wrapper"]["program"], "reason": reason}
        return jsondata.fill(self.data["texts"]["wrapper_failed"], values)

    def _held_back(self, terminal: str, state: str) -> Attempt | None:
        """Why nothing may be typed into a session in ``state``, or ``None`` between two turns."""
        texts = self.data["texts"]
        if not state:
            reason = jsondata.fill(texts["wrapper_no_session"], {"terminal": terminal})
            return Attempt("wrapper", Result.UNAVAILABLE, reason)
        if state not in self.data["wrapper"]["send_when"]:
            return Attempt("wrapper", Result.DEFERRED, texts["wrapper_busy"])
        return None

    def send(self, endpoint: Endpoint, line: str, bound: float) -> Attempt:
        """Type ``line`` into the endpoint's terminal, only between two turns of its session.

        ``done`` is a finished turn nobody has looked at yet: the wrapper's own condition cannot name
        it, so it is looked up first. A turn that starts in between only queues the line, and the
        wrapper itself refuses a session that is blocked on a dialog.
        """
        document, reason = self._look(endpoint.terminal)
        if document is None:
            return Attempt("wrapper", Result.UNAVAILABLE, reason)
        state = _session_state(document)
        return self._held_back(endpoint.terminal, state) or self._type(endpoint.terminal, line, state, bound)

    def _type(self, terminal: str, line: str, state: str, bound: float) -> Attempt:
        texts, spec = self.data["texts"], self.data["wrapper"]
        try:
            ran = self._run("send", {"terminal": terminal, "line": line}, bound, spec["send_when"][state])
        except subprocess.TimeoutExpired:
            values = {"program": spec["program"], "seconds": f"{bound:g}"}
            return Attempt("wrapper", Result.DEFERRED, jsondata.fill(texts["wrapper_timeout"], values))
        except OSError as exc:
            return Attempt("wrapper", Result.UNAVAILABLE, str(exc))
        if ran.returncode == 0:
            return Attempt("wrapper", Result.SENT, jsondata.fill(texts["wrapper_sent"], {"terminal": terminal}))
        error = ran.document.get("error")
        kind = error.get("kind") if isinstance(error, Mapping) else None
        if ran.returncode in spec["deferred_exit"] or kind in spec["deferred_kinds"]:
            return Attempt("wrapper", Result.DEFERRED, texts["wrapper_busy"])
        return Attempt("wrapper", Result.UNAVAILABLE, self._failed(ran.reason))

    def _look(self, terminal: str) -> tuple[Mapping | None, str]:
        """The live terminal's document, or ``None`` with why there is none."""
        spec = self.data["wrapper"]
        try:
            ran = self._run("get", {"terminal": terminal}, float(spec["get_bound_s"]))
        except (OSError, subprocess.TimeoutExpired) as exc:
            return None, self._failed(str(exc))
        if ran.returncode != 0:
            return None, self._failed(ran.reason)
        if ran.document.get("state") != spec["live_state"]:
            return None, jsondata.fill(self.data["texts"]["wrapper_not_live"], {"terminal": terminal})
        return ran.document, ""

    def identify(self, terminal: str) -> tuple[Identity | None, str]:
        """What identifies the session in ``terminal`` now, or ``None`` with why it cannot be seen."""
        document, reason = self._look(terminal)
        if document is None:
            return None, reason
        foreground = document.get("foreground") or {}
        status = document.get("status") or {}
        argv = foreground.get("argv") or []
        return (
            Identity(
                address=str(document.get("address") or ""),
                pid=int(document.get("pid") or 0),
                created_ms=int(document.get("created_ms") or 0),
                app=str(status.get("app") or ""),
                program=Path(str(argv[0])).name if argv else "",
                program_pid=int(foreground.get("pid") or 0),
                cwd=str(foreground.get("cwd") or document.get("cwd") or ""),
            ),
            "",
        )

    def state(self, terminal: str) -> str:
        """The session's own status (``idle``, ``working``, ...), or an empty string when it has none."""
        document, _reason = self._look(terminal)
        return _session_state(document or {})

    def turns(self, terminal: str) -> int | None:
        """The session's turn count, or ``None`` when the terminal cannot be seen or names no count.

        The wrapper counts the turns, not their author: a count that moved says only that perhaps
        someone wrote there (design §3.6). A number with no fractional part counts, however it is
        written, up to the last integer a double spells exactly; past it there is no count.
        """
        document, _reason = self._look(terminal)
        turn = (document or {}).get("turn")
        if isinstance(turn, bool) or not isinstance(turn, int | float):
            return None
        if isinstance(turn, float) and not turn.is_integer():
            return None
        return int(turn) if int(turn) <= _SAFE_INT_MAX else None

    def start(self, name: str, cwd: str, argv: Sequence[str]) -> tuple[str, str]:
        """Start ``argv`` in a new background terminal: its address, or an empty one with why."""
        bound = float(self.data["wrapper"]["run_bound_s"])
        try:
            ran = self._run("run", {"name": name, "cwd": cwd}, bound, argv)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return "", self._failed(str(exc))
        if ran.returncode != 0:
            return "", self._failed(ran.reason)
        return str(ran.document.get("address") or name), ""


def start_argv(harness: str, model: str | None, data: Mapping) -> list[str] | None:
    """The argv of an interactive session of ``harness``, or ``None`` when the data declares none."""
    row = data["start"]["harnesses"].get(harness)
    if row is None:
        return None
    extra = [jsondata.fill(item, {"model": model}) for item in row["model"]] if model else []
    return [*row["argv"], *extra]


def _native(data: Mapping) -> Adapter:
    def send(_endpoint: Endpoint, _line: str, _bound: float) -> Attempt:
        return Attempt("native", Result.HANDED, data["texts"]["native_handed"])

    return send


def _manual(data: Mapping) -> Adapter:
    def send(_endpoint: Endpoint, _line: str, _bound: float) -> Attempt:
        return Attempt("manual", Result.HANDED, data["texts"]["manual_handed"])

    return send


def _inbox(data: Mapping) -> Adapter:
    def send(endpoint: Endpoint, line: str, _bound: float) -> Attempt:
        # Named by the line, so a repeated send of the same line is one file.
        path = Path(endpoint.inbox) / f"{hashlib.sha256(line.encode('utf-8')).hexdigest()[:12]}.md"
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            park._write_atomically(path, line + "\n")
        except OSError as exc:
            reason = jsondata.fill(data["texts"]["inbox_failed"], {"reason": str(exc)})
            return Attempt("inbox", Result.UNAVAILABLE, reason)
        return Attempt("inbox", Result.SENT, jsondata.fill(data["texts"]["inbox_written"], {"path": str(path)}))

    return send


def default_adapters(wrapper: Wrapper, data: Mapping, excluded: Collection[str] = ()) -> dict[str, Adapter]:
    """One adapter per channel of the ladder, the wrapper's through ``wrapper``."""
    adapters = {"native": _native(data), "wrapper": wrapper.send, "inbox": _inbox(data), "manual": _manual(data)}
    return {name: adapter for name, adapter in adapters.items() if name not in excluded}
