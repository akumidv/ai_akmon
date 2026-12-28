"""Control: which peer takes a brief, whether the style permits it, how the assignment stands (ADR 0034/D22).

``delivery.py`` carries the one line that names the brief; this module never names a terminal option.
An assignment is one JSON file under ``<dev root>/.local/route/`` of the main checkout; its state is
computed on every read from that file and the peer's report, never from a channel's signal (design §3.5).
A headless target is routed by ``route_headless``, which launches through ``launch.py`` alone.

Exit codes: 0 done, 1 refused or not ready, 2 usage, 3 handed (the agent or the developer must send the
printed line), 4 deferred (the peer is busy; nothing was typed).

Standard library only. The clock, the environment and the current folder are read in ``main`` and
passed down; texts and tables are ``route.json``'s. A path held by a record is read or shown, never run.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import hashlib
import json
import os
import re
import shlex
import sys
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "park"))

import brief as brief_tool
import delivery
import launch
import park
import routing
import session_fill

from common import jsondata, work_style
from common.access_matrix import Actor, actor_from_environment
from common.project_root import ERGON_DIR_NAME, git_common_root, local_root, resolve_project_root

_PEER_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,31}")
_TERMINAL = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,63}")
_MODEL = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:/\[\]-]{0,99}")
_ID = re.compile(r"call-[0-9a-f]{10}")


class RouteRefusedError(Exception):
    """A command that may not be carried out; ``lines`` say why, ``code`` is the exit status."""

    def __init__(self, *lines: str, code: int = 1) -> None:
        super().__init__("; ".join(lines))
        self.lines = lines
        self.code = code


def read_data() -> dict:
    """The line template, bounds and texts (``route.json``), read on the call."""
    return jsondata.read(Path(__file__).parent / "route.json")


@dataclass(frozen=True)
class Context:
    """Everything read at the entry point: where, who, which style, what time, the ways out, and the calling session."""

    root: Path
    main_root: Path
    cwd: Path
    env: Mapping[str, str]
    actor: Actor
    style: str
    sender: str
    data: Mapping
    channels: Mapping
    wrapper: delivery.Wrapper
    adapters: Mapping[str, delivery.Adapter]
    clock: Callable[[], float]
    sleep: Callable[[float], None]
    session_id: str = ""

    @property
    def state_dir(self) -> Path:
        """``<dev root>/.local/route`` of the main checkout, one for every worktree."""
        return local_root(self.main_root) / "route"

    def text(self, key: str, **values: object) -> str:
        """One stored text, filled."""
        filled = {"invocation": self.data["invocation"], **{name: str(value) for name, value in values.items()}}
        return jsondata.fill(self.data["texts"][key], filled)


@dataclass(frozen=True)
class Peer:
    """A session the developer enrolled, with the channels it has."""

    name: str
    harness: str
    native: str = ""
    terminal: str = ""
    inbox: bool = False
    worktree: str = ""
    identity: Mapping | None = None


@dataclass(frozen=True)
class Assignment:
    """One brief handed to one peer. ``closed`` holds the developer's decisions; the rest of the state is computed."""

    id: str
    peer: str
    brief: str
    report: str
    worktree: str
    writes: bool
    incarnation: int
    closed: str
    returns: tuple[str, ...]
    attempts: tuple[Mapping, ...]

    def current(self) -> list[Mapping]:
        """The attempts of the current incarnation."""
        return [attempt for attempt in self.attempts if attempt["incarnation"] == self.incarnation]


@dataclass(frozen=True)
class Report:
    """What the report file says to this assignment: ``none``, ``foreign``, ``acknowledged`` or ``ready``."""

    kind: str
    found: str = ""
    body: str = ""


# --------------------------------------------------------------------------------------
# files: peers, assignments, the lock
# --------------------------------------------------------------------------------------


def _stamp(epoch: float) -> str:
    return datetime.datetime.fromtimestamp(epoch, datetime.UTC).isoformat(timespec="seconds")


def _epoch(stamp: str) -> float:
    return datetime.datetime.fromisoformat(stamp).timestamp()


def _save(document: object, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    park._write_atomically(path, json.dumps(document, indent=2, ensure_ascii=False) + "\n")


@contextlib.contextmanager
def _locked(context: Context, key: str) -> Iterator[None]:
    """Hold the lock of ``key``; a second command on the same key is refused, never queued."""
    path = context.state_dir / "locks" / f"{hashlib.sha256(key.encode('utf-8')).hexdigest()[:16]}.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        park._write_exclusive(path, f"{os.getpid()}\n")
    except FileExistsError:
        stale = context.data["lock_stale_s"]
        with contextlib.suppress(OSError):
            if context.clock() - path.stat().st_mtime > stale:
                raise RouteRefusedError(context.text("locked_stale", path=path, seconds=stale)) from None
        raise RouteRefusedError(context.text("locked", path=path)) from None
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


def read_peers(context: Context) -> dict[str, Peer]:
    """The enrolled peers by name; none enrolled is an empty mapping."""
    path = context.state_dir / "peers.json"
    if not path.is_file():
        return {}
    try:
        return {name: Peer(name=name, **row) for name, row in json.loads(path.read_text("utf-8"))["peers"].items()}
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise RouteRefusedError(context.text("broken", path=path)) from exc


def write_peers(peers: Mapping[str, Peer], context: Context) -> None:
    """Persist the peers atomically."""
    rows = {name: {key: value for key, value in asdict(peer).items() if key != "name"} for name, peer in peers.items()}
    _save({"peers": rows}, context.state_dir / "peers.json")


def _assignment_path(assignment_id: str, context: Context) -> Path:
    return context.state_dir / "assignments" / f"{assignment_id}.json"


def _load_assignment(path: Path, context: Context) -> Assignment:
    try:
        row = json.loads(path.read_text("utf-8"))
        return Assignment(**{**row, "returns": tuple(row["returns"]), "attempts": tuple(row["attempts"])})
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise RouteRefusedError(context.text("broken", path=path)) from exc


def read_assignment(assignment_id: str, context: Context) -> Assignment:
    """The record of ``assignment_id``; a malformed id or a missing record is refused."""
    if not _ID.fullmatch(assignment_id):
        raise RouteRefusedError(context.text("bad_id", id=assignment_id), code=context.data["exit"]["usage"])
    path = _assignment_path(assignment_id, context)
    if not path.is_file():
        raise RouteRefusedError(context.text("unknown_id", id=assignment_id))
    return _load_assignment(path, context)


def read_assignments(context: Context) -> list[Assignment]:
    """Every assignment, by id."""
    paths = sorted((context.state_dir / "assignments").glob("call-*.json"))
    return [_load_assignment(path, context) for path in paths]


def write_assignment(assignment: Assignment, context: Context) -> None:
    """Persist one assignment atomically."""
    _save(asdict(assignment), _assignment_path(assignment.id, context))


# --------------------------------------------------------------------------------------
# the report and the computed state
# --------------------------------------------------------------------------------------


def _ack(assignment: Assignment, context: Context) -> str:
    values = {"id": assignment.id, "incarnation": str(assignment.incarnation)}
    return jsondata.fill(context.data["ack"], values)


def read_report(assignment: Assignment, context: Context) -> Report:
    """What the report file says: the first line acknowledges, the last non-empty one closes (BOM, CRLF allowed)."""
    try:
        text = Path(assignment.report).read_bytes().decode("utf-8-sig", errors="replace")
    except OSError:
        return Report("none")
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    while lines and not lines[-1]:
        lines.pop()
    if not lines or not lines[0]:
        return Report("none")
    if lines[0] != _ack(assignment, context):
        return Report("foreign", found=lines[0])
    ready = jsondata.fill(context.data["ready"], {"id": assignment.id})
    if len(lines) > 1 and lines[-1] == ready:
        return Report("ready", body="\n".join(lines[1:-1]))
    last = lines[-1]
    marker = context.data["ready"].partition("{{id}}")[0]
    return Report("acknowledged", found=last if len(lines) > 1 and last.startswith(marker) else "")


_FENCE_CHARS = "`~"
_FENCE_MIN = 3


def _fence_open(line: str) -> tuple[str, int] | None:
    """The (character, length) of an opening code fence in a left-stripped line.

    CommonMark's rule: at least three of one character, and a backtick fence's info string holds no backtick.
    """
    if not line or line[0] not in _FENCE_CHARS:
        return None
    char = line[0]
    size = 0
    while size < len(line) and line[size] == char:
        size += 1
    if size < _FENCE_MIN:
        return None
    if char == "`" and "`" in line[size:]:
        return None
    return char, size


def _fence_close(line: str, fence: tuple[str, int]) -> bool:
    """Whether a left-and-right-stripped line closes ``fence``.

    The same character, at least the opening's length, and nothing after it but white space.
    """
    char, size = fence
    return len(line) >= size and line.count(char) == len(line)


def _developer_lines(body: str, context: Context) -> list[str]:
    """The values of the report's developer lines, outside fenced code blocks; the prefix is data.

    An unclosed fence runs to the end of the report.
    """
    prefix = context.data["developer_prefix"]
    values: list[str] = []
    fence: tuple[str, int] | None = None
    for line in body.split("\n"):
        stripped = line.lstrip()
        if fence is not None:
            if _fence_close(stripped.rstrip(), fence):
                fence = None
            continue
        opened = _fence_open(stripped)
        if opened is not None:
            fence = opened
            continue
        candidate = stripped
        for marker in ("- ", "* "):
            if candidate.startswith(marker):
                candidate = candidate[len(marker) :]
                break
        if candidate.startswith(prefix):
            values.append(candidate[len(prefix) :].strip())
    return values


def _delivered(assignment: Assignment) -> Mapping | None:
    """The last attempt of this incarnation that sent the line, if any."""
    sent = [attempt for attempt in assignment.current() if attempt["result"] == delivery.Result.SENT]
    return sent[-1] if sent else None


def state_of(assignment: Assignment, context: Context) -> str:
    """``accepted``, ``released``, ``reported``, ``working``, ``unknown``, ``sent``, ``returned`` or ``ready``."""
    if assignment.closed:
        return assignment.closed
    report = read_report(assignment, context)
    if report.kind == "ready":
        return "reported"
    if report.kind == "acknowledged":
        return "working"
    sent = _delivered(assignment)
    if sent is None:
        return "returned" if assignment.returns else "ready"
    bound = delivery.bound_of(sent["channel"], context.channels)
    return "unknown" if context.clock() - _epoch(sent["at"]) > bound else "sent"


def _notes(assignment: Assignment, context: Context) -> list[str]:
    report = read_report(assignment, context)
    if not report.found:
        return []
    return [context.text("foreign", report=assignment.report, found=report.found, expected=_ack(assignment, context))]


def _view(assignment: Assignment, context: Context) -> dict[str, object]:
    current = assignment.current()
    return {
        "id": assignment.id,
        "state": state_of(assignment, context),
        "peer": assignment.peer,
        "incarnation": assignment.incarnation,
        "channel": current[-1]["channel"] if current else "-",
        "brief": assignment.brief,
        "report": assignment.report,
        "notes": _notes(assignment, context),
    }


# --------------------------------------------------------------------------------------
# enrolment and opening
# --------------------------------------------------------------------------------------


def _refuse_autonomous(context: Context) -> None:
    if context.actor is Actor.AUTONOMOUS:
        raise RouteRefusedError(context.text("autonomous"))


def _check_peer_name(name: str, context: Context) -> None:
    if not _PEER_NAME.fullmatch(name):
        raise RouteRefusedError(context.text("bad_name", name=name), code=context.data["exit"]["usage"])


def _check_value(value: str, pattern: re.Pattern[str], what: str, context: Context) -> None:
    if not pattern.fullmatch(value):
        raise RouteRefusedError(
            context.text("bad_value", what=what, value=repr(value)), code=context.data["exit"]["usage"]
        )


def _channel_names(peer: Peer) -> str:
    names = [name for name, has in (("native", peer.native), ("wrapper", peer.terminal), ("inbox", peer.inbox)) if has]
    return ",".join([*names, "manual"])


def _identity(terminal: str, context: Context) -> Mapping:
    identity, reason = context.wrapper.identify(terminal)
    if identity is None:
        raise RouteRefusedError(context.text("no_terminal", terminal=terminal, reason=reason))
    return asdict(identity)


def enroll(peer: Peer, context: Context, *, replace_existing: bool = False) -> list[str]:
    """Record ``peer`` as one the developer lets work go to; a terminal is identified now."""
    _refuse_autonomous(context)
    _check_peer_name(peer.name, context)
    _check_value(peer.harness, _PEER_NAME, "harness", context)
    if peer.native and (not peer.native.isprintable() or len(peer.native) > context.data["native_name_max"]):
        raise RouteRefusedError(context.text("bad_value", what="native name", value=repr(peer.native)), code=2)
    if peer.terminal:
        _check_value(peer.terminal, _TERMINAL, "terminal", context)
    with _locked(context, "peers"):
        peers = read_peers(context)
        if peer.name in peers and not replace_existing:
            raise RouteRefusedError(context.text("enrolled_already", name=peer.name))
        if peer.terminal:
            peer = replace(peer, identity=_identity(peer.terminal, context))
        write_peers({**peers, peer.name: peer}, context)
        # Enrolling again removes the kept state: it is another session.
        with contextlib.suppress(OSError):
            _care_path(peer.name, context).unlink()
    return [context.text("enrolled", name=peer.name, channels=_channel_names(peer))]


def _concrete_model(harness: str, model: str, context: Context) -> str:
    """``model`` with an alias of the launch layer's provider table replaced by its concrete id."""
    registry = routing.load_registry(Path(__file__).resolve().parents[2], context.root)
    if harness not in registry.get("providers", {}):
        return model
    stored = routing.read_model_aliases(context.root)
    return routing.resolve_opinion_model(registry, stored, harness, model, context.root) or model


def open_session(name: str, harness: str, worktree: Path, model: str | None, context: Context) -> list[str]:
    """Start a session in a terminal, wait a short bound for it to be idle, and enrol it; nothing is typed."""
    _refuse_autonomous(context)
    _check_peer_name(name, context)
    if model:
        _check_value(model, _MODEL, "model", context)
    if not worktree.is_dir():
        raise RouteRefusedError(context.text("bad_value", what="worktree", value=str(worktree)))
    declared = context.channels["start"]
    if harness not in declared["harnesses"]:
        names = ", ".join(declared["harnesses"])
        raise RouteRefusedError(context.text("open_no_harness", harness=harness, declared=names))
    if name in read_peers(context):
        raise RouteRefusedError(context.text("enrolled_already", name=name))
    try:
        concrete = _concrete_model(harness, model, context) if model else None
    except ValueError as exc:
        raise RouteRefusedError(str(exc)) from exc
    argv = delivery.start_argv(harness, concrete, context.channels)
    terminal, reason = context.wrapper.start(name, str(worktree), argv)
    if not terminal:
        raise RouteRefusedError(context.text("open_failed", reason=reason))
    deadline = context.clock() + declared["idle_wait_s"]
    idle = False
    while not idle and context.clock() < deadline:
        idle = context.wrapper.state(terminal) == declared["idle_state"]
        if not idle:
            context.sleep(declared["poll_s"])
    enroll(Peer(name, harness, terminal=terminal, worktree=str(worktree)), context)
    key = "open_idle" if idle else "open_attention"
    return [context.text(key, name=name, terminal=terminal, seconds=declared["idle_wait_s"])]


# --------------------------------------------------------------------------------------
# sending
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class SendRequest:
    """What ``send`` is asked."""

    brief: Path
    peer: str
    report: Path | None = None
    worktree: Path | None = None
    writes: bool = False
    confirmed: bool = False


@dataclass(frozen=True)
class Outcome:
    """A command's lines, its JSON document and its exit status."""

    lines: Sequence[str]
    document: object
    code: int = 0


@dataclass(frozen=True)
class _Sent:
    """The delivery step of one send: the attempts, the ladder's gaps, and the line they carried."""

    attempts: Sequence[delivery.Attempt]
    gaps: Sequence[str]
    line: str


def _card(peer: str, context: Context) -> str | None:
    """The peer's standing card as its absolute path, or None when it holds none.

    Raises:
        RouteRefusedError: the card cannot be read, is not a regular file, or holds more than the bound.
    """
    path = context.state_dir / context.data["cards_folder"] / f"{peer}.md"
    try:
        # Path.stat, not Path.exists(): its error set is the twin's, whatever the interpreter's pathlib does.
        try:
            path.stat()
        except (FileNotFoundError, NotADirectoryError):
            return None
        if not path.is_file():
            raise RouteRefusedError(context.text("card_unreadable", path=path))
        text = path.read_text(encoding="utf-8")
    except RouteRefusedError:
        raise
    except (OSError, UnicodeDecodeError) as exc:
        raise RouteRefusedError(context.text("card_unreadable", path=path)) from exc
    if not text.strip():
        return None
    count = len(text.splitlines())
    if count > context.data["card_max_lines"]:
        raise RouteRefusedError(context.text("card_long", path=path, count=count, max=context.data["card_max_lines"]))
    return str(path)


def _line(assignment: Assignment, context: Context, card: str | None) -> str:
    """The sent line, from the card read once before the send; it never re-reads the card."""
    values = {
        "brief": assignment.brief,
        "report": assignment.report,
        "ack": _ack(assignment, context),
        "ready": jsondata.fill(context.data["ready"], {"id": assignment.id}),
    }
    line = jsondata.fill(context.data["line"], values)
    if card is not None:
        line += jsondata.fill(context.data["line_card"], {"card": card})
    if assignment.returns:
        line += jsondata.fill(context.data["line_remarks"], {"remarks": assignment.returns[-1]})
    return line


def _endpoint(peer: Peer, context: Context) -> delivery.Endpoint:
    address = str((peer.identity or {}).get("address") or peer.terminal)
    return delivery.Endpoint(
        harness=peer.harness,
        sender=context.sender,
        native=peer.native,
        terminal=address if peer.terminal else "",
        inbox=str(context.state_dir / "inbox" / peer.name) if peer.inbox else "",
    )


def _wrapper_gone(peer: Peer, endpoint: delivery.Endpoint, context: Context) -> dict[str, str]:
    """Why the wrapper is out for this send, or refuse the send when the terminal runs another session."""
    if not peer.terminal:
        return {}
    current, reason = context.wrapper.identify(endpoint.terminal)
    if current is None:
        return {"wrapper": reason}
    if delivery.Identity(**(peer.identity or {})).differs(current):
        raise RouteRefusedError(context.text("changed", name=peer.name, harness=peer.harness, terminal=peer.terminal))
    return {}


def _channels(assignment: Assignment, offered: delivery.Ladder, context: Context) -> tuple[str, ...]:
    first: dict[str, float] = {}
    for attempt in assignment.current():
        if attempt["result"] != delivery.Result.UNAVAILABLE:
            first.setdefault(attempt["channel"], _epoch(attempt["at"]))
    return delivery.remaining(offered.channels, first, context.clock(), context.channels)


def _find(brief: str, context: Context) -> Assignment | None:
    """The assignment of this brief that is not accepted."""
    for assignment in read_assignments(context):
        if assignment.brief == brief and assignment.closed != "accepted":
            return assignment
    return None


def _checked_path(path: Path, context: Context) -> Path:
    resolved = (context.cwd / path).resolve()
    if "\n" in str(resolved) or "\r" in str(resolved):
        raise RouteRefusedError(context.text("bad_path", path=repr(str(resolved))))
    return resolved


def _check_brief(path: Path, root: Path, context: Context) -> None:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise RouteRefusedError(context.text("no_file", path=path)) from exc
    try:
        brief_tool.check_brief(text, root, brief_tool._texts())
    except brief_tool.BriefError as exc:
        raise RouteRefusedError(
            *(context.text("brief", path=path, problem=problem) for problem in exc.problems)
        ) from exc


def _check_writes(worktree: str, context: Context) -> None:
    """The tree of an assignment that writes, and the sender that holds it (R2, places of work)."""
    tree = _write_tree(worktree, context)
    if not context.sender or not context.session_id:
        raise RouteRefusedError(context.text("write_no_sender"))
    _write_hold(tree, context)


def _write_tree(worktree: str, context: Context) -> Path:
    """The tree the assignment writes in: its worktree field, else the root the command was given."""
    folder = Path(worktree) if worktree else context.root
    if not folder.is_dir():
        raise RouteRefusedError(context.text("write_no_folder", path=folder))
    tree = park.tree_of(folder, context.root)
    if tree not in park.project_trees(context.root):
        raise RouteRefusedError(context.text("write_not_a_tree", path=tree))
    return tree


def _write_hold(tree: Path, context: Context) -> None:
    """Refuse the write when the tree is held by another live lease, or by no lease at all."""
    clock = launch.lease_context(context.clock())
    judged = park.TreeContext(context.root, park._texts(), clock)
    holder = park.Holder(context.sender, context.session_id, clock.machine, str(tree))
    try:
        holdings = park.tree_holdings(tree, judged)
    except park.ParkError as exc:
        raise RouteRefusedError(context.text("write_bad_lease", reason=exc)) from exc
    others = [pair for pair in holdings if not pair[1].holder.same_as(holder)]
    if others:
        unit, lease = others[0]
        raise RouteRefusedError(
            context.text("write_tree_held", tree=tree, unit=park.unit_name(unit), holder=lease.holder.label())
        )
    if not any(pair[1].holder.same_as(holder) for pair in holdings):
        key, values = _write_take(tree, context.root)
        raise RouteRefusedError(context.text(key, tree=tree, **values))


def _write_take(tree: Path, root: Path) -> tuple[str, dict[str, object]]:
    """The stored text naming how to take the tree: the athlos of a job worktree, the tree for the main checkout."""
    if tree == park.project_trees(root)[0]:
        return "write_take_tree", {}
    unit = park.worktree_unit(tree)
    if unit is not None and tree.parent.name == park._WORKTREES_DIR:
        return "write_take_job", {"ergon": unit[0], "number": unit[1]}
    return "write_take_other", {}


def _prepare(request: SendRequest, peer: Peer, brief: str, context: Context) -> Assignment:
    """The assignment this send is for: the brief's open one, repeated, or a new one; nothing is written."""
    existing = _find(brief, context)
    report = str(_checked_path(request.report, context)) if request.report else ""
    worktree = str(_checked_path(request.worktree, context)) if request.worktree else ""
    if existing is None:
        return Assignment(
            id=launch.new_call_id(),
            peer=peer.name,
            brief=brief,
            report=report or str(Path(brief).parent / context.data["report_name"]),
            worktree=worktree or peer.worktree,
            writes=request.writes,
            incarnation=1,
            closed="",
            returns=(),
            attempts=(),
        )
    if existing.closed == "released":
        return replace(
            existing,
            peer=peer.name,
            report=report or existing.report,
            worktree=worktree or peer.worktree or existing.worktree,
            writes=request.writes or existing.writes,
            incarnation=existing.incarnation + 1,
            closed="",
        )
    if existing.peer != peer.name:
        raise RouteRefusedError(context.text("other_peer", id=existing.id, peer=existing.peer))
    state = state_of(existing, context)
    if state in ("working", "reported"):
        raise RouteRefusedError(context.text("started", id=existing.id, state=state, peer=existing.peer))
    for field, given in (("report", report), ("worktree", worktree)):
        if given and given != getattr(existing, field):
            value = getattr(existing, field)
            raise RouteRefusedError(context.text("changed_field", id=existing.id, field=field, value=value))
    if request.writes and not existing.writes:
        raise RouteRefusedError(context.text("changed_field", id=existing.id, field="writes", value=False))
    sent = _delivered(existing)
    if sent is not None and state == "sent":
        until = _stamp(_epoch(sent["at"]) + delivery.bound_of(sent["channel"], context.channels))
        raise RouteRefusedError(context.text("waiting", id=existing.id, channel=sent["channel"], until=until))
    return existing


def send(request: SendRequest, context: Context) -> Outcome:
    """Create the assignment of a brief to a peer, or repeat it, and deliver its one line."""
    _refuse_autonomous(context)
    _check_peer_name(request.peer, context)
    peer = read_peers(context).get(request.peer)
    if peer is None:
        raise RouteRefusedError(context.text("stranger", name=request.peer))
    brief = _checked_path(request.brief, context)
    if not brief.is_file():
        raise RouteRefusedError(context.text("no_file", path=brief))
    with _locked(context, str(brief)):
        assignment = _prepare(request, peer, str(brief), context)
        _check_brief(brief, Path(assignment.worktree or context.root), context)
        if assignment.report == assignment.brief:
            raise RouteRefusedError(context.text("report_is_brief"))
        for other in read_assignments(context):
            if other.id != assignment.id and not other.closed and other.report == assignment.report:
                raise RouteRefusedError(context.text("report_taken", report=other.report, id=other.id))
        if assignment.writes:
            _check_writes(assignment.worktree, context)
        # The card is read once here, before the record is written and before the controlling print;
        # the line is built from it and the delivery, the print and the document all carry that line.
        card = _card(request.peer, context)
        endpoint = _endpoint(peer, context)
        gone = _wrapper_gone(peer, endpoint, context)
        offered = delivery.ladder(endpoint, context.channels)
        channels = _channels(assignment, offered, context)
        if context.style == "controlling" and not request.confirmed:
            usable = [channel for channel in channels if channel not in gone]
            raise RouteRefusedError(context.text("controlling", peer=peer.name, brief=brief, channel=usable[0]))
        # The record is on disk before anything leaves, so a crash after a send cannot lose the
        # assignment; the peer's lock is held from before the record is written until the attempts
        # are written, so an act on the same peer cannot type between them.
        with _locked(context, peer.name):
            write_assignment(assignment, context)
            line = _line(assignment, context, card)
            out = {name: delivery.unavailable(name, reason) for name, reason in gone.items()}
            adapters = {**context.adapters, **out}
            attempts = delivery.deliver(endpoint, line, channels, adapters, context.channels)
            now = _stamp(context.clock())
            rows = tuple(
                {"incarnation": assignment.incarnation, **asdict(attempt), "result": str(attempt.result), "at": now}
                for attempt in attempts
            )
            write_assignment(replace(assignment, attempts=assignment.attempts + rows), context)
    return _sent_outcome(assignment, peer, _Sent(attempts, offered.gaps, line), context)


def _sent_outcome(assignment: Assignment, peer: Peer, sent: _Sent, context: Context) -> Outcome:
    last = sent.attempts[-1]
    values = {
        "id": assignment.id,
        "peer": peer.name,
        "channel": last.channel,
        "native": peer.native,
        "line": sent.line,
    }
    if last.result is delivery.Result.SENT:
        following, code = context.text("next_sent", **values), "done"
    elif last.result is delivery.Result.HANDED:
        following, code = context.text(f"next_{last.channel}", **values), "handed"
    else:
        following, code = context.text("next_deferred", brief=assignment.brief, **values), "deferred"
    lines = [context.text("assignment", result=last.result, reason=last.reason, **values)]
    lines += [context.text("skipped", channel=item.channel, reason=item.reason) for item in sent.attempts[:-1]]
    lines += [context.text("gap", gap=gap) for gap in sent.gaps]
    lines.append(following)
    document = {
        "id": assignment.id,
        "incarnation": assignment.incarnation,
        "channel": last.channel,
        "result": str(last.result),
        "reason": last.reason,
        "gaps": list(sent.gaps),
        "native": peer.native if last.channel == "native" else "",
        "line": sent.line,
        "next": following,
    }
    return Outcome(lines, document, context.data["exit"][code])


def record_sent(assignment_id: str, channel: str, context: Context) -> list[str]:
    """Record that a handed line was really sent."""
    brief = read_assignment(assignment_id, context).brief
    with _locked(context, brief):
        assignment = read_assignment(assignment_id, context)
        handed = [
            attempt
            for attempt in assignment.current()
            if attempt["channel"] == channel and attempt["result"] == delivery.Result.HANDED
        ]
        if assignment.closed or not handed:
            raise RouteRefusedError(context.text("not_handed", id=assignment.id, channel=channel))
        row = {**handed[-1], "result": str(delivery.Result.SENT), "at": _stamp(context.clock())}
        write_assignment(replace(assignment, attempts=(*assignment.attempts, row)), context)
    return [context.text("recorded", id=assignment_id, channel=channel)]


# --------------------------------------------------------------------------------------
# status, acceptance, return, release
# --------------------------------------------------------------------------------------


def status(assignment_id: str, context: Context) -> Outcome:
    """How one assignment, or every one, stands."""
    found = [read_assignment(assignment_id, context)] if assignment_id else read_assignments(context)
    views = [_view(assignment, context) for assignment in found]
    lines: list[str] = []
    for view in views:
        lines.append(context.text("status", **{key: value for key, value in view.items() if key != "notes"}))
        lines.extend(view["notes"])
    return Outcome(lines or [context.text("none")], views[0] if assignment_id else views)


def wait(assignment_id: str, timeout: float, context: Context) -> Outcome:
    """Poll the files until the state changes or the bound passes; 0 only for a reported or accepted one."""
    if not 0 <= timeout <= context.data["wait_max_s"]:
        usage = context.data["exit"]["usage"]
        raise RouteRefusedError(context.text("wait_range", max=context.data["wait_max_s"]), code=usage)
    assignment = read_assignment(assignment_id, context)
    first = state_of(assignment, context)
    current = assignment.current()
    # A deferred send left nothing on its way, so there is nothing to wait for: it is sent again.
    on_its_way = bool(current) and current[-1]["result"] != delivery.Result.DEFERRED
    deadline = context.clock() + (timeout if on_its_way or first == "working" else 0)
    state = first
    while state == first and state not in ("reported", "accepted", "released") and context.clock() < deadline:
        context.sleep(context.data["wait_poll_s"])
        state = state_of(read_assignment(assignment_id, context), context)
    outcome = status(assignment_id, context)
    return replace(outcome, code=0 if state in ("reported", "accepted") else 1)


def _reported(assignment: Assignment, context: Context) -> Report:
    if assignment.closed:
        raise RouteRefusedError(context.text("closed", id=assignment.id, state=assignment.closed))
    report = read_report(assignment, context)
    if report.kind != "ready":
        state = state_of(assignment, context)
        raise RouteRefusedError(
            context.text("not_reported", id=assignment.id, state=state), *_notes(assignment, context)
        )
    return report


def accept(assignment_id: str, context: Context) -> list[str]:
    """Close a ready report that passes its contract, and append the one evaluation row; nothing is committed."""
    _refuse_autonomous(context)
    brief = read_assignment(assignment_id, context).brief
    with _locked(context, brief):
        assignment = read_assignment(assignment_id, context)
        report = _reported(assignment, context)
        try:
            brief_tool.check_report(report.body, brief_tool._texts())
        except brief_tool.BriefError as exc:
            problems = (context.text("report_problem", path=assignment.report, problem=item) for item in exc.problems)
            raise RouteRefusedError(*problems) from exc
        values = _developer_lines(report.body, context)
        if not any(values):
            raise RouteRefusedError(context.text("no_developer_line", id=assignment_id))
        instructions = [value for value in values if value and value != "none"]
        peers = read_peers(context)
        harness = peers[assignment.peer].harness if assignment.peer in peers else "unknown"
        sent = [item for item in assignment.attempts if item["result"] == delivery.Result.SENT]
        first = _epoch(sent[0]["at"]) if sent else context.clock()
        size = Path(assignment.brief).stat().st_size if Path(assignment.brief).is_file() else 0
        row = launch.EvaluationRow(
            call_id=assignment.id,
            operation=context.data["operation"],
            role="",
            target_kind=context.data["target_kind"],
            carrier=harness,
            model=routing.launch_texts()["unknown_model"],
            effort=None,
            tokens=None,
            context_bytes=size,
            wall_ms=max(0, round((context.clock() - first) * 1000)),
        )
        # The peer's lock is taken before the row is appended, so a refused acceptance leaves no
        # row; the count is kept after the assignment is closed — the wrapper that does not answer,
        # or a peer with no terminal, keeps null, and an acceptance whose count cannot be kept
        # succeeds all the same and says so in one line of its own.
        peer = peers.get(assignment.peer)
        not_kept = ""
        with _locked(context, assignment.peer):
            launch.append_evaluation(row, launch.evaluations_path(context.main_root))
            write_assignment(replace(assignment, closed="accepted"), context)
            turn = context.wrapper.turns(peer.terminal) if peer is not None and peer.terminal else None
            try:
                _write_care(Care(turn=turn, cleared_at=""), assignment.peer, context)
            except OSError:
                not_kept = context.text("care_keep_failed", path=_care_path(assignment.peer, context))
    lines = [context.text("accepted", id=assignment_id)]
    lines += [context.text("developer_word", instruction=value) for value in instructions]
    if not_kept:
        lines.append(not_kept)
    return lines


def return_report(assignment_id: str, remarks: Path, context: Context) -> Outcome:
    """Write numbered remarks beside the brief, open the next incarnation and send it; two returns at most."""
    _refuse_autonomous(context)
    source = _checked_path(remarks, context)
    try:
        text = source.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise RouteRefusedError(context.text("no_file", path=source)) from exc
    brief = read_assignment(assignment_id, context).brief
    with _locked(context, brief):
        assignment = read_assignment(assignment_id, context)
        _reported(assignment, context)
        # The card is read before the remarks file is written, so a refused return leaves nothing changed.
        _card(assignment.peer, context)
        count = len(assignment.returns)
        if count >= context.data["max_returns"]:
            raise RouteRefusedError(context.text("too_many", id=assignment.id, count=count))
        path = Path(brief).with_name(f"{Path(brief).stem}-remarks-{assignment.id}-{count + 1}.md")
        # The peer's lock is taken before the remarks file is written, so a refused return leaves
        # no file and no record, and the retry is not refused because of one.
        with _locked(context, assignment.peer):
            try:
                park._write_exclusive(path, text)
            except FileExistsError as exc:
                raise RouteRefusedError(context.text("remarks_taken", path=path)) from exc
            returned = replace(
                assignment, incarnation=assignment.incarnation + 1, returns=(*assignment.returns, str(path))
            )
            write_assignment(returned, context)
    head = context.text("returned", id=assignment.id, path=path)
    try:
        outcome = send(SendRequest(Path(brief), assignment.peer), context)
    except RouteRefusedError as exc:
        raise RouteRefusedError(head, *exc.lines, code=exc.code) from exc
    return replace(outcome, lines=[head, *outcome.lines])


def release(assignment_id: str, context: Context) -> list[str]:
    """State that the peer has stopped, so another may take the assignment."""
    _refuse_autonomous(context)
    brief = read_assignment(assignment_id, context).brief
    with _locked(context, brief):
        assignment = read_assignment(assignment_id, context)
        if assignment.closed:
            raise RouteRefusedError(context.text("closed", id=assignment.id, state=assignment.closed))
        write_assignment(replace(assignment, closed="released"), context)
    return [context.text("released", id=assignment.id, peer=assignment.peer)]


# --------------------------------------------------------------------------------------
# the fill and the advice, between assignments (R17)
# --------------------------------------------------------------------------------------


def _ergon(brief: str) -> str | None:
    """The ergon a brief belongs to: the path part right after ``.ergon``; ``None`` when the path holds none."""
    parts = Path(brief).parts
    for index, part in enumerate(parts[:-1]):
        if part == ERGON_DIR_NAME:
            return parts[index + 1]
    return None


def _last_delivered(assignments: Sequence[Assignment]) -> Assignment | None:
    """The peer's last delivered assignment: the newest ``at`` among the ``sent`` attempts, over all of them."""
    best: tuple[float, Assignment] | None = None
    for assignment in assignments:
        sent = [attempt for attempt in assignment.attempts if attempt["result"] == delivery.Result.SENT]
        if not sent:
            continue
        newest = max(_epoch(attempt["at"]) for attempt in sent)
        if best is None or newest > best[0]:
            best = (newest, assignment)
    return best[1] if best is not None else None


@dataclass(frozen=True, kw_only=True)
class Care:
    """What ``<state dir>/care/<peer>.json`` keeps: the terminal's turn count and when the session was cleared."""

    turn: int | None
    cleared_at: str = ""


def _care_path(peer: str, context: Context) -> Path:
    return context.state_dir / context.data["care_folder"] / f"{peer}.json"


def _read_care(peer: str, context: Context) -> Care:
    """The kept state of ``peer``; an absent file is no kept count and no clear, a broken one is refused."""
    path = _care_path(peer, context)
    try:
        path.stat()
    except FileNotFoundError:
        return Care(turn=None, cleared_at="")
    except OSError:
        raise RouteRefusedError(context.text("broken", path=path)) from None
    if not path.is_file():
        raise RouteRefusedError(context.text("broken", path=path))
    try:
        row = json.loads(path.read_text("utf-8"))
        if set(row) != {"turn", "cleared_at"}:
            raise ValueError
        turn = _kept_turn(row["turn"])
        cleared = _kept_cleared(row["cleared_at"])
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        raise RouteRefusedError(context.text("broken", path=path)) from None
    return Care(turn=turn, cleared_at=cleared)


def _kept_turn(value: object) -> int | None:
    """A kept count: ``None``, or a number with no fractional part up to the safe bound; else broken."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError
    if isinstance(value, float) and not value.is_integer():
        raise ValueError
    turn = int(value)
    if turn > session_fill._SAFE_INT_MAX:
        raise ValueError
    return turn


def _kept_cleared(value: object) -> str:
    """A kept clear: empty, or exactly the form ``_stamp`` writes at a real time; else broken."""
    if not isinstance(value, str):
        raise ValueError
    if value and (_STAMP.fullmatch(value) is None or _stamp_broken(value)):
        raise ValueError
    return value


#: The form ``_stamp`` writes and no other; a ``cleared_at`` outside it is a broken record.
_STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00")


def _stamp_broken(stamp: str) -> bool:
    """Whether a stamp of the right form is not a real time."""
    try:
        _epoch(stamp)
    except ValueError:
        return True
    return False


def _write_care(care: Care, peer: str, context: Context) -> None:
    """Persist the kept state atomically."""
    _save({"turn": care.turn, "cleared_at": care.cleared_at}, _care_path(peer, context))


def _keep_care(peer: Peer, context: Context, care: Care, cleared_at: str | None = None) -> None:
    """Keep the terminal's count again when an act is done; the wrapper that does not answer keeps null."""
    turn = context.wrapper.turns(peer.terminal) if peer.terminal else None
    _write_care(Care(turn=turn, cleared_at=care.cleared_at if cleared_at is None else cleared_at), peer.name, context)


def _cleared_since(care: Care, delivered: Assignment | None) -> bool:
    """Whether the session was cleared at or after the peer's last delivered attempt."""
    if not care.cleared_at or delivered is None:
        return False
    sent = max(_epoch(attempt["at"]) for attempt in delivered.attempts if attempt["result"] == delivery.Result.SENT)
    return _epoch(care.cleared_at) >= sent


def _context_fill(care: Care, delivered: Assignment | None, peer: Peer, context: Context) -> session_fill.Fill:
    """The fill of the peer's context, the clear counted in.

    A session cleared since the last delivered attempt has no readable record, and its fill is
    unknown with its own reason.
    """
    if _cleared_since(care, delivered):
        return session_fill.Fill(tokens=None, window=None, estimated=False, unknown=CLEARED)
    return _fill(delivered, peer, context)


#: The fill's unknown reason for a session cleared since the last assignment; route's own, not session_fill's.
CLEARED = "cleared"

#: The unknown-fill codes and the text each reads with.
_UNKNOWN_TEXTS = {
    session_fill.NO_READER: "care_unknown_no_reader",
    session_fill.NO_ASSIGNMENT: "care_unknown_no_assignment",
    session_fill.NO_RECORD: "care_unknown_no_record",
    session_fill.MANY_RECORDS: "care_unknown_many_records",
    session_fill.NO_FILL: "care_unknown_no_fill",
    CLEARED: "care_unknown_cleared",
}


def _home(env: Mapping[str, str], variable: str) -> Path | None:
    """A harness home named by the environment (``_learn._home``'s rule); ``None`` takes the reader's default."""
    named = env.get(variable)
    return Path(named) if named else None


def _fill(delivered: Assignment | None, peer: Peer, context: Context) -> session_fill.Fill:
    """The fill of the peer's context, read from the record of its last delivered assignment."""
    if delivered is None:
        return session_fill.Fill(tokens=None, window=None, estimated=False, unknown=session_fill.NO_ASSIGNMENT)
    sent = [attempt for attempt in delivered.attempts if attempt["result"] == delivery.Result.SENT]
    since = datetime.datetime.fromtimestamp(min(_epoch(attempt["at"]) for attempt in sent), datetime.UTC)
    acks = tuple(
        jsondata.fill(context.data["ack"], {"id": delivered.id, "incarnation": str(number)})
        for number in range(1, delivered.incarnation + 1)
    )
    return session_fill.peer_fill(
        session_fill.FillRequest(
            layout=context.data["record_layouts"].get(peer.harness, ""),
            root=context.main_root,
            since=since,
            acks=acks,
            session_id=context.session_id,
            claude_home=_home(context.env, "CLAUDE_CONFIG_DIR"),
            codex_home=_home(context.env, "CODEX_HOME"),
        )
    )


def _threshold(fill: session_fill.Fill, context: Context) -> int:
    """The cap or the share of the window, whichever is less; without a window the cap. Integer math, no float."""
    cap = context.data["threshold_tokens"]
    if fill.window is None:
        return cap
    return min(cap, fill.window * context.data["threshold_percent"] // 100)


def _clause_key(next_path: Path | None, next_ergon: str | None, last_ergon: str | None) -> str:
    """The text key naming why the ergons do not compare, or ``""`` when they do."""
    if next_path is None:
        return "care_no_next"
    if next_ergon is None:
        return "care_next_not_ergon"
    if last_ergon is None:
        return "care_last_not_ergon"
    return ""


def _advice(
    fill: session_fill.Fill, next_path: Path | None, next_ergon: str | None, last_ergon: str | None, threshold: int
) -> tuple[str, str, str]:
    """``(word, reason key, clause key)``: the same ergon reads the fill, another clears, a clause sits before."""
    comparable = next_path is not None and next_ergon is not None and last_ergon is not None
    if comparable and next_ergon != last_ergon:
        return "clear", "care_clear", ""
    clause = "" if comparable else _clause_key(next_path, next_ergon, last_ergon)
    if fill.tokens is not None and fill.tokens >= threshold:
        return "compact", "care_compact", clause
    if fill.tokens is None:
        return "go on", "care_go_unknown", clause
    return "go on", "care_go_on", clause


def _fill_text(fill: session_fill.Fill, delivered: Assignment | None, peer: Peer, context: Context) -> str:
    """The fill as the line shows it: the number, an estimate's mark, or ``unknown`` with its reason."""
    if fill.tokens is not None:
        return str(fill.tokens) + (context.text("care_estimate") if fill.estimated else "")
    if fill.unknown == session_fill.NO_READER:
        values = {"harness": peer.harness}
    elif fill.unknown in (session_fill.NO_ASSIGNMENT, session_fill.NO_FILL):
        values = {"peer": peer.name}
    else:
        values = {"peer": peer.name, "id": delivered.id if delivered is not None else ""}
    return context.text("care_unknown_fill", reason=context.text(_UNKNOWN_TEXTS[fill.unknown], **values))


def _percent_text(fill: session_fill.Fill, context: Context) -> str:
    """The share of the window, rounded down; absent without a fill or a window."""
    if fill.tokens is None or fill.window is None:
        return context.text("care_absent")
    return context.text("care_percent", value=fill.tokens * 100 // fill.window)


def care(peer_name: str, next_brief: Path | None, context: Context) -> Outcome:
    """How full the peer's context is and what to do with it before the next assignment; changes nothing."""
    _refuse_autonomous(context)
    _check_peer_name(peer_name, context)
    peer = read_peers(context).get(peer_name)
    if peer is None:
        raise RouteRefusedError(context.text("stranger", name=peer_name))
    next_path = None
    if next_brief is not None:
        next_path = _checked_path(next_brief, context)
        if not next_path.is_file():
            raise RouteRefusedError(context.text("no_file", path=next_path))
    assignments = read_assignments(context)
    mine = [assignment for assignment in assignments if assignment.peer == peer_name]
    delivered = _last_delivered(mine)
    kept = _read_care(peer_name, context)
    cleared = _cleared_since(kept, delivered)
    fill = _context_fill(kept, delivered, peer, context)
    threshold = _threshold(fill, context)
    next_ergon = _ergon(str(next_path)) if next_path is not None else None
    last_ergon = _ergon(delivered.brief) if delivered is not None else None
    open_block = next((item for item in mine if not item.closed), None)
    blocker = delivered if delivered is not None and not delivered.closed else open_block
    if blocker is not None:
        word, reason = "wait", context.text("care_wait", id=blocker.id)
    elif cleared:
        word, reason = "go on", context.text("care_cleared_advice")
    else:
        word, reason_key, clause_key = _advice(fill, next_path, next_ergon, last_ergon, threshold)
        reason = context.text(reason_key)
        if clause_key:
            reason = f"{context.text(clause_key)}; {reason}"
    lines = [
        context.text(
            "care_line",
            peer=peer_name,
            fill=_fill_text(fill, delivered, peer, context),
            window=fill.window if fill.window is not None else context.text("care_absent"),
            percent=_percent_text(fill, context),
            threshold=threshold,
        ),
        context.text("care_advice", word=word, reason=reason),
    ]
    document = {
        "peer": peer_name,
        "fill": fill.tokens,
        "window": fill.window,
        "estimated": fill.estimated,
        "threshold": threshold,
        "next_ergon": next_ergon,
        "last_ergon": last_ergon,
        "advice": word,
        "reason": reason,
    }
    return Outcome(lines, document, context.data["exit"]["done"])


# --------------------------------------------------------------------------------------
# the acts: compact and clear, typed between assignments (R17, R18)
# --------------------------------------------------------------------------------------


def _care_peer(peer_name: str, context: Context) -> tuple[Peer, list[Assignment]]:
    """The checks every care act shares: the style, the name, the enrolment."""
    _refuse_autonomous(context)
    _check_peer_name(peer_name, context)
    peer = read_peers(context).get(peer_name)
    if peer is None:
        raise RouteRefusedError(context.text("stranger", name=peer_name))
    return peer, [item for item in read_assignments(context) if item.peer == peer_name]


def _open_block(mine: Sequence[Assignment]) -> Assignment | None:
    """The peer's open assignment: one not closed, reported or not accepted alike."""
    return next((item for item in mine if not item.closed), None)


def _care_terminal(peer: Peer, context: Context) -> None:
    """Refuse when the terminal cannot be seen or runs another session."""
    current, reason = context.wrapper.identify(peer.terminal)
    if current is None:
        raise RouteRefusedError(context.text("no_terminal", terminal=peer.terminal, reason=reason))
    if delivery.Identity(**(peer.identity or {})).differs(current):
        raise RouteRefusedError(context.text("changed", name=peer.name, harness=peer.harness, terminal=peer.terminal))


def _handed(peer: Peer, command: str, context: Context) -> Outcome:
    """The developer acts: one line naming the peer and, when the harness has a row, the command."""
    if command:
        line = context.text("care_handed", peer=peer.name, command=command)
    else:
        line = context.text("care_handed_blank", peer=peer.name, harness=peer.harness)
    document = {"peer": peer.name, "harness": peer.harness, "command": command, "result": "handed"}
    return Outcome([line], document, context.data["exit"]["handed"])


@dataclass(frozen=True, kw_only=True)
class _CareRead:
    """What the act reads before typing: the kept state, the fill, and the assignment its record comes from."""

    care: Care
    before: session_fill.Fill
    delivered: Assignment | None


def _care_consent(verb: str, peer: Peer, command: str, read: _CareRead, context: Context) -> None:
    """Refuse the act that lacks the developer's word, naming what is missing."""
    if verb == "clear":
        raise RouteRefusedError(context.text("care_ask_clear"))
    if context.style == "controlling":
        raise RouteRefusedError(context.text("care_controlling", peer=peer.name, command=command))
    now = context.wrapper.turns(peer.terminal)
    if now is None or read.care.turn is None or now != read.care.turn:
        raise RouteRefusedError(
            context.text(
                "care_ask_turns",
                peer=peer.name,
                now=context.text("care_absent") if now is None else str(now),
                kept=context.text("care_absent") if read.care.turn is None else str(read.care.turn),
            )
        )
    if read.before.tokens is None:
        raise RouteRefusedError(context.text("care_ask_fill", peer=peer.name))


def _watch_compaction(
    before: session_fill.Fill, delivered: Assignment | None, peer: Peer, context: Context
) -> session_fill.Fill | None:
    """Poll the record until a compaction newer than ``before`` shows, or the bound passes."""
    deadline = context.clock() + context.data["compact_wait_s"]
    while True:
        after = _fill(delivered, peer, context)
        if after.estimated and after.tokens != before.tokens:
            return after
        if context.clock() >= deadline:
            return None
        context.sleep(context.data["wait_poll_s"])


def _compacted(peer: Peer, command: str, read: _CareRead, context: Context) -> Outcome:
    """After the compact was typed: keep the count, and say whether the record shows a compaction.

    A session cleared since the last assignment is not watched: its old record cannot show the new
    compaction, and a record that already ended in one is never reported as the new one.
    """
    after = None if read.before.unknown == CLEARED else _watch_compaction(read.before, read.delivered, peer, context)
    _keep_care(peer, context, read.care)
    document = {
        "peer": peer.name,
        "command": command,
        "result": "compacted" if after is not None else "no_compaction",
        "fill_before": read.before.tokens,
        "fill_after": after.tokens if after is not None else None,
    }
    if after is None:
        line = context.text("care_no_compaction", command=command, peer=peer.name)
        return Outcome([line], document, context.data["exit"]["refused"])
    lines = [
        context.text("care_typed", command=command, peer=peer.name),
        context.text(
            "care_compacted", before=_fill_text(read.before, read.delivered, peer, context), after=after.tokens
        ),
    ]
    return Outcome(lines, document)


@dataclass(frozen=True)
class _CareRequest:
    """What ``compact`` and ``clear`` are asked."""

    verb: str
    peer: str
    confirmed: bool = False


def _care_act(request: _CareRequest, context: Context) -> Outcome:
    """Type the harness's own command into the peer's session between assignments, and say what came of it.

    The peer and its assignments are read inside the lock, so an assignment written while the act
    takes the lock is seen and nothing is typed.
    """
    with _locked(context, request.peer):
        peer, mine = _care_peer(request.peer, context)
        blocker = _open_block(mine)
        if blocker is not None:
            raise RouteRefusedError(context.text("care_wait", id=blocker.id))
        row = context.data["care_commands"].get(peer.harness)
        command = str(row[request.verb]) if row is not None else ""
        if row is None or "measured" not in row or not peer.terminal:
            return _handed(peer, command, context)
        _care_terminal(peer, context)
        kept = _read_care(peer.name, context)
        delivered = _last_delivered(mine)
        read = _CareRead(care=kept, before=_context_fill(kept, delivered, peer, context), delivered=delivered)
        if not request.confirmed:
            _care_consent(request.verb, peer, command, read, context)
        endpoint = _endpoint(peer, context)
        attempt = delivery.deliver(endpoint, command, ("wrapper",), context.adapters, context.channels)[-1]
        if attempt.result is delivery.Result.DEFERRED:
            document = {"peer": peer.name, "command": command, "result": "deferred", "reason": attempt.reason}
            return Outcome([attempt.reason], document, context.data["exit"]["deferred"])
        if attempt.result is not delivery.Result.SENT:
            raise RouteRefusedError(attempt.reason)
        if request.verb == "clear":
            _keep_care(peer, context, read.care, cleared_at=_stamp(context.clock()))
            document = {"peer": peer.name, "command": command, "result": "cleared"}
            return Outcome([context.text("care_cleared", command=command, peer=peer.name)], document)
        return _compacted(peer, command, read, context)


# --------------------------------------------------------------------------------------
# a headless target (R7): through the launch layer, under the athlos lease
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class HeadlessOutcome:
    """A headless route: the launch's result, or the recommendation the developer confirms."""

    lines: tuple[str, ...]
    record: Path | None = None
    result: launch.CallResult | None = None


@dataclass(frozen=True)
class HeadlessWork:
    """One headless route: the call, its brief, where it runs, and under which style and holder."""

    request: launch.CallRequest
    brief: Path
    site: launch.Site
    style: str
    holder: park.Holder
    confirmed: bool = False


def route_headless(
    work: HeadlessWork,
    registry: dict,
    stored: Mapping,
    *,
    data: Mapping | None = None,
    launcher: Callable[..., launch.CallResult] = launch.call,
) -> HeadlessOutcome:
    """Launch the work's call if the style permits it, else record a draft and recommend it.

    Controlling and unconfirmed: nothing is launched; the brief and the command are printed and the round
    record ``<dev root>/.local/route/rounds/<call_id>.json`` reads ``draft``. Otherwise the athlos lease of
    the site's root, when it is a job worktree, is taken through the tree check — so the launch does not
    write beside another session — and released after it, only when it was taken here.

    Raises:
        park.ParkError: another session holds the athlos or the tree.
        routing.LaunchModeError: the launch layer refuses the launch.
    """
    data = data or read_data()
    request, brief, site = work.request, work.brief, work.site
    if work.style == "controlling" and not work.confirmed:
        build = launch.build_write_command if request.mode == routing.WRITE_MODE else launch.build_command
        command = shlex.join(build(registry, stored, request.target, site.root))
        model = request.target.model or routing.default_model_token()
        target = f"{request.target.carrier}:{model}" + (f"@{request.target.effort}" if request.target.effort else "")
        record = local_root(git_common_root(site.root)) / "route" / "rounds" / f"{request.call_id}.json"
        row = {"call_id": request.call_id, "target_kind": request.target_kind, "target": target}
        _save({**row, "brief": str(brief), "command": command, "state": "draft"}, record)
        values = {"target": target, "brief": str(brief), "command": command, "record": str(record)}
        return HeadlessOutcome(tuple(jsondata.fill(data["texts"]["draft"], values).split("\n")), record=record)
    texts = park._texts()
    unit = park.active_unit(site.root, texts)
    folder = park.athlos_folder(unit[0], unit[2]) if unit else None
    taken = False
    if folder is not None:
        taken = park.read_lease(folder, texts) is None
        park.hold_unit_in_tree(folder, work.holder, park.TreeContext(site.root, texts, site.lease))
    try:
        result = launcher(request, registry, stored, site)
    finally:
        if folder is not None and taken:
            park.release_lease(folder)
    return HeadlessOutcome((str(result.report),), result=result)


# --------------------------------------------------------------------------------------
# the command line
# --------------------------------------------------------------------------------------


def _build_parser(data: Mapping) -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    common.add_argument("--project-root", type=Path, default=argparse.SUPPRESS, help="the project root")
    common.add_argument("--session-id", default=argparse.SUPPRESS, help="the sending session, for its work style")
    common.add_argument("--session-provider", default=argparse.SUPPRESS, help="the harness of the sending session")
    parser = argparse.ArgumentParser(
        prog="route",
        description="Hand a brief to another live session and take its report.",
        parents=[common],
        allow_abbrev=False,
    )
    verbs = parser.add_subparsers(dest="verb", required=True)

    def verb(name: str, text: str) -> argparse.ArgumentParser:
        return verbs.add_parser(name, help=text, parents=[common], allow_abbrev=False)

    verb("peers", "list the enrolled peers and their channels")
    command = verb("enroll", "record a peer the developer lets work go to")
    command.add_argument("name")
    command.add_argument("--harness", required=True)
    command.add_argument("--native", default="")
    command.add_argument("--terminal", default="")
    command.add_argument("--inbox", action="store_true")
    command.add_argument("--worktree", type=Path)
    command.add_argument("--replace", action="store_true")
    command = verb("open", "start a session in a terminal and enrol it")
    command.add_argument("name")
    command.add_argument("--harness", required=True)
    command.add_argument("--worktree", type=Path, required=True)
    command.add_argument("--model")
    command = verb("send", "create or repeat an assignment")
    command.add_argument("brief", type=Path)
    command.add_argument("--to", dest="peer", required=True)
    command.add_argument("--report", type=Path)
    command.add_argument("--worktree", type=Path)
    command.add_argument("--writes", action="store_true")
    command.add_argument("--confirmed", action="store_true")
    command.add_argument("--json", action="store_true")
    command = verb("sent", "record that a handed line was sent")
    command.add_argument("id")
    command.add_argument("--channel", required=True, choices=("native", "manual"))
    command = verb("status", "how assignments stand")
    command.add_argument("id", nargs="?", default="")
    command.add_argument("--json", action="store_true")
    command = verb("wait", "poll the files until the state changes")
    command.add_argument("id")
    command.add_argument("--timeout", type=float, default=data["wait_default_s"])
    command.add_argument("--json", action="store_true")
    verb("accept", "close a ready report").add_argument("id")
    command = verb("return", "send a report back with remarks")
    command.add_argument("id")
    command.add_argument("--remarks", type=Path, required=True)
    verb("release", "let another peer take the assignment").add_argument("id")

    _add_care_verbs(verb)
    return parser


def _add_care_verbs(verb: Callable[[str, str], argparse.ArgumentParser]) -> None:
    """The three verbs of the context care: the advice, and the two acts."""
    command = verb("care", "how full a peer's context is, and what to do with it before the next brief")
    command.add_argument("peer")
    command.add_argument("--next", type=Path)
    command.add_argument("--json", action="store_true")
    for name, text in (
        ("compact", "type the harness's own compact command into a peer's session between assignments"),
        ("clear", "type the harness's own clear command into a peer's session between assignments"),
    ):
        command = verb(name, text)
        command.add_argument("peer")
        command.add_argument("--confirmed", action="store_true")
        command.add_argument("--json", action="store_true")


def _style(root: Path, main_root: Path, session_id: str | None) -> str:
    """The style in force: the folder's own session or developer setting, else the main checkout's."""
    data = work_style.read_data()
    found = work_style.resolve(root, session_id, data)
    if found.source not in ("session", "developer") and main_root != root:
        found = work_style.resolve(main_root, session_id, data)
    return found.style


def _peers_verb(_args: argparse.Namespace, context: Context) -> Outcome:
    peers = read_peers(context)
    lines = [
        context.text("peer", name=name, harness=peer.harness, channels=_channel_names(peer))
        for name, peer in sorted(peers.items())
    ]
    return Outcome(lines or [context.text("no_peers")], None)


def _enroll_verb(args: argparse.Namespace, context: Context) -> Outcome:
    worktree = str(_checked_path(args.worktree, context)) if args.worktree else ""
    peer = Peer(args.name, args.harness, args.native, args.terminal, args.inbox, worktree)
    return Outcome(enroll(peer, context, replace_existing=args.replace), None)


def _open_verb(args: argparse.Namespace, context: Context) -> Outcome:
    worktree = _checked_path(args.worktree, context)
    return Outcome(open_session(args.name, args.harness, worktree, args.model, context), None)


def _send_verb(args: argparse.Namespace, context: Context) -> Outcome:
    request = SendRequest(args.brief, args.peer, args.report, args.worktree, args.writes, args.confirmed)
    return send(request, context)


_VERBS: Mapping[str, Callable[[argparse.Namespace, Context], Outcome]] = {
    "peers": _peers_verb,
    "enroll": _enroll_verb,
    "open": _open_verb,
    "send": _send_verb,
    "sent": lambda args, context: Outcome(record_sent(args.id, args.channel, context), None),
    "status": lambda args, context: status(args.id, context),
    "wait": lambda args, context: wait(args.id, args.timeout, context),
    "accept": lambda args, context: Outcome(accept(args.id, context), None),
    "return": lambda args, context: return_report(args.id, args.remarks, context),
    "release": lambda args, context: Outcome(release(args.id, context), None),
    "care": lambda args, context: care(args.peer, args.next, context),
    "compact": lambda args, context: _care_act(_CareRequest("compact", args.peer, args.confirmed), context),
    "clear": lambda args, context: _care_act(_CareRequest("clear", args.peer, args.confirmed), context),
}


@dataclass(frozen=True)
class Ports:
    """What ``main`` takes from the outside world; a field left ``None`` is the process's own.

    ``adapters`` replaces channel adapters by name.
    """

    environ: Mapping[str, str] | None = None
    cwd: Path | None = None
    clock: Callable[[], float] = time.time
    sleep: Callable[[float], None] = time.sleep
    adapters: Mapping[str, delivery.Adapter] | None = None


def main(argv: Sequence[str] | None = None, ports: Ports | None = None) -> int:
    """CLI entry point."""
    ports = ports or Ports()
    data = read_data()
    args = _build_parser(data).parse_args(argv)
    env = os.environ if ports.environ is None else ports.environ
    here = Path.cwd() if ports.cwd is None else ports.cwd
    root, notice = resolve_project_root(getattr(args, "project_root", None), here)
    if notice:
        print(notice, file=sys.stderr)
        return data["exit"]["refused"]
    main_root = git_common_root(root) or root
    marked = next((row for row in data["sessions"] if env.get(row["marker"])), None)
    sender = getattr(args, "session_provider", "") or (marked["harness"] if marked else "")
    session_id = getattr(args, "session_id", "") or (env.get(marked["session_id"], "") if marked else "")
    channels = delivery.read_data()
    wrapper = delivery.Wrapper(env, channels)
    context = Context(
        root=root,
        main_root=main_root,
        cwd=here,
        env=env,
        actor=actor_from_environment(env),
        style=_style(root, main_root, session_id or None),
        sender=sender,
        data=data,
        channels=channels,
        wrapper=wrapper,
        adapters={**delivery.default_adapters(wrapper, channels), **(ports.adapters or {})},
        clock=ports.clock,
        sleep=ports.sleep,
        session_id=session_id,
    )
    try:
        outcome = _VERBS[args.verb](args, context)
    except RouteRefusedError as exc:
        for line in exc.lines:
            print(f"route: {line}", file=sys.stderr)
        return exc.code
    except (OSError, jsondata.DataFileError) as exc:
        print(f"route: {exc}", file=sys.stderr)
        return data["exit"]["refused"]
    if getattr(args, "json", False):
        print(json.dumps(outcome.document, ensure_ascii=False))
    else:
        print("\n".join(outcome.lines))
    return outcome.code


if __name__ == "__main__":
    raise SystemExit(main())
