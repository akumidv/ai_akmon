"""Dispatch: the declared carrier and model for an operation, and the selection over it.

A **dispatch** is one declared entry — operation, role, carrier, model, effort and the constraints
under which it may run (ADR 0034/D01). The tool lists the declared dispatches and selects one for
an operation in one of four modes (the design §3.2):

- ``off`` — today's behaviour exactly: the session's own carrier serves the operation;
- ``named`` — the session names a dispatch by id;
- ``explicit`` — the session names ``carrier:model@effort``;
- ``auto`` — the measured rows rank the eligible dispatches; a missing or stale measurement is a
  typed *no-route*, never a silent fallback to another carrier.

The declarations are layered data: the shipped ``dispatches.json``, then the project's routing
overlay, then the developer's own ``<dev root>/.local/dispatches.json``. The strongest layer that
declares an operation and a role wins for it.

A target is read and validated by the launch layer (``routing.launch_target``, ADR 0034/D09), never
here: a dispatch can name nothing the second opinion would refuse.

Standard library only. The JavaScript twin is ``js/tools/model_routing/dispatch.mjs``: the same
input gives the same answer on both sides (ADR 0020 D01).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
# The tree root, so the shared ``common`` package resolves (see ``second_opinion.py``).
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import launch
import routing

from common.project_root import local_root, resolve_project_root
from common.record import records_package_mode

#: The selection modes, in the order of authority; the first is the default.
MODES = ("off", "named", "explicit", "auto")

#: The file name of the shipped declarations, beside this module.
DISPATCHES_FILE = "dispatches.json"


class DispatchError(ValueError):
    """A dispatch declaration is not usable; the message names the file and the entry."""


@dataclass(frozen=True)
class Dispatch:
    """One declared dispatch: the pair that may serve an operation, with its constraints."""

    id: str
    operation: str
    role: str
    carrier: str
    model: str
    effort: str | None
    write: bool
    data_classes: tuple[str, ...]
    recipient_classes: tuple[str, ...]
    source: str
    problem: str = ""

    def target(self) -> str:
        """The pair as a command line spells it: ``carrier:model`` or ``carrier:model@effort``."""
        return f"{self.carrier}:{self.model}" + (f"@{self.effort}" if self.effort else "")


@dataclass(frozen=True)
class Request:
    """What the session asks for: the operation, the role, the mode and the constraints."""

    operation: str
    role: str = ""
    mode: str = "off"
    dispatch_id: str = ""
    explicit: str = ""
    write: bool = False
    data_class: str = ""
    recipient_class: str = ""
    cases_sha: str = ""


@dataclass(frozen=True)
class Selection:
    """The outcome of a selection: what serves the operation, or why nothing does.

    ``status`` is one of ``off`` (the session's own carrier serves it), ``ok`` (a dispatch was
    chosen), ``refused`` (the request cannot be served as it was asked), ``invalid-target`` (the
    launch layer refuses the target the session named) and ``no-route`` (nothing is eligible, and
    the check that failed is named).
    """

    status: str
    dispatch: Dispatch | None = None
    reason: str = ""


def shipped_path(akmon_dir: Path) -> Path:
    """The shipped declarations: the tree's own ``dispatches.json``."""
    return akmon_dir / "tools" / "model_routing" / DISPATCHES_FILE


def local_path(project_root: Path) -> Path:
    """The developer's own declarations, in the checkout's local layer."""
    return local_root(project_root) / DISPATCHES_FILE


def _read_json(path: Path) -> Mapping[str, object]:
    """One JSON object; anything else is an error naming the file."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise DispatchError(f"{path}: not valid JSON") from exc
    if not isinstance(document, Mapping):
        raise DispatchError(f"{path}: not a JSON object")
    return document


def _entries(document: Mapping[str, object]) -> list[Mapping[str, object]]:
    """The ``dispatches`` list of a declaration file; a file without one declares nothing."""
    entries = document.get("dispatches")
    if entries is None:
        return []
    if not isinstance(entries, list):
        raise DispatchError("'dispatches' is not a list")
    return [entry for entry in entries if isinstance(entry, Mapping)]


def _text(entry: Mapping[str, object], key: str, source: str) -> str:
    """One required text field of an entry; a missing one is an error naming the entry."""
    value = entry.get(key)
    if not isinstance(value, str) or not value:
        raise DispatchError(f"{source}: dispatch '{entry.get('id', '?')}' needs a '{key}'")
    return value


def _texts(entry: Mapping[str, object], key: str, source: str) -> tuple[str, ...]:
    """One optional list of texts; a missing one is an empty list."""
    value = entry.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise DispatchError(f"{source}: dispatch '{entry.get('id', '?')}' needs a list of '{key}'")
    return tuple(value)


def _dispatch(entry: Mapping[str, object], source: str) -> Dispatch:
    """One entry as a dispatch; a field that is missing or of the wrong type is an error."""
    effort = entry.get("effort")
    if effort is not None and not isinstance(effort, str):
        raise DispatchError(f"{source}: dispatch '{entry.get('id', '?')}' needs a text 'effort'")
    write = entry.get("write", False)
    if not isinstance(write, bool):
        raise DispatchError(f"{source}: dispatch '{entry.get('id', '?')}' needs a boolean 'write'")
    return Dispatch(
        id=_text(entry, "id", source),
        operation=_text(entry, "operation", source),
        role=_text(entry, "role", source),
        carrier=_text(entry, "carrier", source),
        model=_text(entry, "model", source),
        effort=effort or None,
        write=write,
        data_classes=_texts(entry, "data_classes", source),
        recipient_classes=_texts(entry, "recipient_classes", source),
        source=source,
    )


def _layers(akmon_dir: Path, project_root: Path | None) -> list[list[Dispatch]]:
    """The layers of declarations, weakest first."""
    layers: list[list[Dispatch]] = []
    shipped = shipped_path(akmon_dir)
    if shipped.is_file():
        layers.append([_dispatch(entry, str(shipped)) for entry in _entries(_read_json(shipped))])
    if project_root is not None:
        overlays = (
            routing.overlay_path(project_root),
            routing.local_overlay_path(project_root),
            local_path(project_root),
        )
        layers.extend(
            [_dispatch(entry, str(path)) for entry in _entries(_read_json(path))] for path in overlays if path.is_file()
        )
    return layers


def read_dispatches(akmon_dir: Path, project_root: Path | None = None) -> list[Dispatch]:
    """The declared dispatches; the strongest layer that declares an operation and a role wins."""
    layers = _layers(akmon_dir, project_root)
    winners: dict[tuple[str, str], list[Dispatch]] = {}
    for layer in reversed(layers):
        grouped: dict[tuple[str, str], list[Dispatch]] = {}
        for dispatch in layer:
            grouped.setdefault((dispatch.operation, dispatch.role), []).append(dispatch)
        for key, group in grouped.items():
            winners.setdefault(key, group)
    ordered: list[Dispatch] = []
    seen: set[tuple[str, str]] = set()
    for layer in layers:
        for dispatch in layer:
            key = (dispatch.operation, dispatch.role)
            if key in seen:
                continue
            seen.add(key)
            ordered.extend(winners[key])
    return ordered


def validated(
    dispatches: Sequence[Dispatch], registry: Mapping[str, object], project_root: Path | None
) -> list[Dispatch]:
    """The dispatches with ``problem`` set where the launch layer refuses the declared target (R3.3)."""
    checked: list[Dispatch] = []
    for dispatch in dispatches:
        try:
            routing.launch_target(dict(registry), dispatch.target(), project_root)
        except (ValueError, KeyError) as exc:
            checked.append(replace(dispatch, problem=str(exc.args[0])))
        else:
            checked.append(dispatch)
    return checked


def constraint_refusal(dispatch: Dispatch, request: Request) -> str:
    """Why the dispatch may not serve the request, or an empty string when it may."""
    if dispatch.problem:
        return f"dispatch '{dispatch.id}' is invalid ({dispatch.source}): {dispatch.problem}"
    if request.write and not dispatch.write:
        return f"dispatch '{dispatch.id}' is read-only and the request may write"
    if request.data_class and request.data_class not in dispatch.data_classes:
        allowed = ", ".join(dispatch.data_classes) or "none"
        return f"dispatch '{dispatch.id}' may not carry the data class '{request.data_class}' (it may carry {allowed})"
    if request.recipient_class and request.recipient_class not in dispatch.recipient_classes:
        allowed = ", ".join(dispatch.recipient_classes) or "none"
        return (
            f"dispatch '{dispatch.id}' may not hand its result to '{request.recipient_class}'"
            f" (it may hand to {allowed})"
        )
    return ""


def read_score_rows(path: Path) -> list[Mapping[str, object]]:
    """The score rows of a profile ledger, read as they are; a missing file has none."""
    if not path.is_file():
        return []
    rows: list[Mapping[str, object]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text:
            continue
        try:
            row = json.loads(text)
        except ValueError:
            continue
        if isinstance(row, Mapping):
            rows.append(row)
    return rows


def passing_row(
    rows: Sequence[Mapping[str, object]], dispatch: Dispatch, cases_sha: str
) -> tuple[Mapping[str, object] | None, str]:
    """The passing score row of the dispatch's pair on the current case set, or why there is none."""
    if not cases_sha:
        return None, "the current case-set hash is unknown"
    passing = [
        row
        for row in rows
        if row.get("target") == dispatch.carrier
        and row.get("model") == dispatch.model
        and row.get("cases_sha") == cases_sha
        and bool(row.get("sufficient"))
        and not row.get("failed")
    ]
    if not passing:
        return None, f"no passing score row for {dispatch.target()} on case set {cases_sha}"
    return passing[-1], ""


def _pass_rate(row: Mapping[str, object]) -> float:
    """The pass rate of a score row, or zero when it carries none."""
    metrics = row.get("metrics")
    value = metrics.get("pass_rate") if isinstance(metrics, Mapping) else None
    return float(value) if isinstance(value, (int, float)) else 0.0


def _select_named(dispatches: Sequence[Dispatch], request: Request) -> Selection:
    """The dispatch the session named, or the refusal that says why it cannot serve."""
    fitting = [dispatch for dispatch in dispatches if dispatch.operation == request.operation]
    chosen = next((dispatch for dispatch in dispatches if dispatch.id == request.dispatch_id), None)
    if chosen is None:
        names = ", ".join(dispatch.id for dispatch in fitting) or "none"
        return Selection(
            "refused",
            reason=(f"no dispatch '{request.dispatch_id}'; the dispatches that fit '{request.operation}' are: {names}"),
        )
    if chosen.operation != request.operation:
        return Selection(
            "refused",
            reason=(f"dispatch '{chosen.id}' serves the operation '{chosen.operation}', not '{request.operation}'"),
        )
    if request.role and chosen.role != request.role:
        return Selection(
            "refused",
            reason=f"dispatch '{chosen.id}' serves the role '{chosen.role}', not '{request.role}'",
        )
    if refusal := constraint_refusal(chosen, request):
        return Selection("refused", reason=refusal)
    return Selection("ok", chosen)


def _select_explicit(request: Request, registry: Mapping[str, object], project_root: Path | None) -> Selection:
    """The pair the session named outright, or the launch layer's refusal of it."""
    try:
        target = routing.launch_target(dict(registry), request.explicit, project_root)
    except (ValueError, KeyError) as exc:
        return Selection("invalid-target", reason=str(exc.args[0]))
    dispatch = Dispatch(
        id=f"explicit:{target.carrier}:{target.model or routing.default_model_token()}",
        operation=request.operation,
        role=request.role,
        carrier=target.carrier,
        model=target.model or routing.default_model_token(),
        effort=target.effort,
        write=False,
        data_classes=(),
        recipient_classes=(),
        source="explicit",
    )
    return Selection("ok", dispatch)


def _select_auto(
    dispatches: Sequence[Dispatch],
    request: Request,
    rows: Sequence[Mapping[str, object]],
) -> Selection:
    """The eligible dispatch with the best measured row, or the typed no-route that says why not.

    Automatic selection may only narrow: a dispatch that admission refuses is out, and a dispatch
    without a fresh passing score row is out. Nothing here falls back to another carrier.
    """
    candidates = [
        dispatch
        for dispatch in dispatches
        if dispatch.operation == request.operation and (not request.role or dispatch.role == request.role)
    ]
    reasons: list[str] = []
    admissible: list[Dispatch] = []
    for dispatch in candidates:
        refusal = constraint_refusal(dispatch, request)
        if refusal:
            reasons.append(refusal)
        else:
            admissible.append(dispatch)
    if not admissible:
        return Selection(
            "no-route",
            reason="; ".join(reasons) or f"no dispatch serves the operation '{request.operation}'",
        )
    eligible: list[tuple[Dispatch, Mapping[str, object]]] = []
    for dispatch in admissible:
        row, reason = passing_row(rows, dispatch, request.cases_sha)
        if row is None:
            reasons.append(reason)
        else:
            eligible.append((dispatch, row))
    if not eligible:
        return Selection("no-route", reason="; ".join(reasons) or "no dispatch is eligible")
    eligible.sort(key=lambda item: (-_pass_rate(item[1]), item[0].id))
    return Selection("ok", eligible[0][0])


def select(
    dispatches: Sequence[Dispatch],
    request: Request,
    registry: Mapping[str, object],
    rows: Sequence[Mapping[str, object]] = (),
    project_root: Path | None = None,
) -> Selection:
    """The dispatch that serves the request, or the outcome that says why none does.

    ``dispatches`` come from ``validated``: an entry the launch layer refuses is never selectable.
    """
    if request.mode == "off":
        return Selection("off", reason="the session's own carrier serves the operation")
    if request.mode == "named":
        return _select_named(dispatches, request)
    if request.mode == "explicit":
        return _select_explicit(request, registry, project_root)
    if request.mode == "auto":
        return _select_auto(dispatches, request, rows)
    return Selection("refused", reason=f"unknown mode '{request.mode}' (the modes are {', '.join(MODES)})")


def list_lines(dispatches: Sequence[Dispatch], operation: str = "", role: str = "") -> list[str]:
    """One line per declared dispatch: its id, its place and its pair; an invalid one names its layer and why."""
    lines: list[str] = []
    for dispatch in dispatches:
        if operation and dispatch.operation != operation:
            continue
        if role and dispatch.role != role:
            continue
        if dispatch.problem:
            lines.append(
                f"{dispatch.id} {dispatch.operation} {dispatch.role} invalid {dispatch.source}: {dispatch.problem}"
            )
            continue
        lines.append(
            f"{dispatch.id} {dispatch.operation} {dispatch.role} {dispatch.target()}"
            f" write={'true' if dispatch.write else 'false'}"
            f" data={','.join(dispatch.data_classes)} recipient={','.join(dispatch.recipient_classes)}"
        )
    return lines


def _standard_tree_root(project_root: Path) -> Path:
    """The tree the shipped declarations are read from: the mount for mounted modes, this tree otherwise."""
    mounted = routing.aitna_root(project_root) / "akmon"
    if not records_package_mode(project_root) and mounted.is_dir():
        return mounted
    return Path(__file__).resolve().parents[2]


def _build_parser() -> argparse.ArgumentParser:
    """The command line: ``list`` and ``select``."""
    parser = argparse.ArgumentParser(
        prog="dispatch",
        description="List the declared dispatches and select one for an operation.",
    )
    parser.add_argument(
        "--project-root",
        type=Path,
        default=None,
        help="the project root (default: the nearest)",
    )
    commands = parser.add_subparsers(dest="verb", required=True)
    listing = commands.add_parser("list", help="list the declared dispatches")
    listing.add_argument("--operation", default="", help="only the dispatches of this operation")
    listing.add_argument("--role", default="", help="only the dispatches of this role")
    choosing = commands.add_parser("select", help="select the dispatch that serves an operation")
    choosing.add_argument("--operation", required=True, help="the operation to serve")
    choosing.add_argument("--role", default="", help="the role that may take it")
    choosing.add_argument("--mode", default="off", choices=MODES, help="the selection mode (default: off)")
    choosing.add_argument("--id", dest="dispatch_id", default="", help="the dispatch to name (mode named)")
    choosing.add_argument("--explicit", default="", help="the pair to name (mode explicit): carrier:model@effort")
    choosing.add_argument("--cases-sha", default="", help="the hash of the case set the score rows must match")
    choosing.add_argument("--scores", default="", help="a profile ledger to read the score rows from")
    choosing.add_argument("--dry-run", action="store_true", help="also print the carrier's command for the choice")
    choosing.add_argument(
        "--write",
        action="store_true",
        help="the work may write: refused unless the carrier declares a write fence and this is a job worktree",
    )
    choosing.add_argument(
        "--session-provider",
        default="",
        help="the carrier the working session runs on (default: the bound session); another carrier is disclosed",
    )
    choosing.add_argument("--data-class", default="", help="the data class the work may carry")
    choosing.add_argument("--recipient-class", default="", help="the class that may receive the result")
    return parser


def _print_command(dispatch: Dispatch, registry: Mapping[str, object], project_root: Path, *, write: bool) -> int:
    """Print the argv the launch layer builds for the chosen dispatch (no prompt); 2 when it cannot be built."""
    try:
        target = routing.launch_target(dict(registry), dispatch.target(), project_root)
        stored = routing.read_model_aliases(project_root)
        build = launch.build_write_command if write else launch.build_command
        command = build(dict(registry), stored, target, project_root)
    except (ValueError, KeyError) as exc:
        print(f"dispatch: {exc.args[0]}", file=sys.stderr)
        return 2
    print(" ".join(command))
    return 0


def _session_carrier(args: argparse.Namespace, registry: Mapping[str, object], project_root: Path) -> str | None:
    """The carrier the session runs on: the flag, else the bound session, else ``None`` when nothing names it."""
    if args.session_provider:
        return str(args.session_provider)
    try:
        config = routing.read_local_config(project_root)
        return routing.resolve_session(dict(registry), config).provider
    except routing.SessionUnknownError:
        return None


def _substitution_notice(chosen: Dispatch, request: Request, session_carrier: str | None) -> str | None:
    """The one line that discloses a selection that leaves the session's own carrier, else ``None`` (R6)."""
    reason = launch.substitution_reason(request.mode, chosen.id, chosen.target())
    model = None if chosen.model == routing.default_model_token() else chosen.model
    return launch.substitution_notice(session_carrier, chosen.carrier, model, reason)


def _write_refusal(chosen: Dispatch, registry: Mapping[str, object], project_root: Path) -> str:
    """Why the write-capable launch of the chosen dispatch may not run here, or an empty string when it may (R2)."""
    try:
        launch.check_write_launch(dict(registry), chosen.carrier, project_root, launch.lease_context(time.time()))
    except routing.LaunchModeError as exc:
        return str(exc)
    return ""


def _report(
    selection: Selection, args: argparse.Namespace, request: Request, registry: Mapping[str, object], root: Path
) -> int:
    """Print the outcome of a selection and return its exit code (the codes are ``main``'s)."""
    if selection.status == "ok" and selection.dispatch is not None:
        chosen = selection.dispatch
        if args.write and (refusal := _write_refusal(chosen, registry, root)):
            print(f"dispatch: {refusal}", file=sys.stderr)
            return 2
        print(f"{chosen.id} {chosen.target()}")
        if notice := _substitution_notice(chosen, request, _session_carrier(args, registry, root)):
            print(notice, file=sys.stderr)
        return _print_command(chosen, registry, root, write=args.write) if args.dry_run else 0
    if selection.status == "off":
        print("off")
        return 0
    if selection.status == "no-route":
        print(f"no-route: {selection.reason}")
        return 3
    print(f"dispatch: {selection.reason}", file=sys.stderr)
    return 2 if selection.status == "invalid-target" else 1


def main(argv: list[str] | None = None) -> int:
    """CLI entry point: list the declared dispatches, or select one for an operation.

    Exit codes: 0 the selection is made (or the mode is off), 1 the request is refused, 2 a usage
    error, a target the launch layer refuses, or a write-capable launch that cannot be fenced to a job
    worktree under its lease, 3 nothing is eligible and the outcome is a typed no-route. A selection
    that leaves the session's own carrier prints one line of disclosure on stderr.
    """
    args = _build_parser().parse_args(argv)
    root, root_notice = resolve_project_root(args.project_root)
    if root_notice:
        print(root_notice, file=sys.stderr)
    akmon_dir = _standard_tree_root(root)
    try:
        registry = routing.load_registry(akmon_dir, root)
        dispatches = validated(read_dispatches(akmon_dir, root), registry, root)
    except (DispatchError, ValueError, OSError) as exc:
        print(f"dispatch: {exc}", file=sys.stderr)
        return 2
    if args.verb == "list":
        for line in list_lines(dispatches, args.operation, args.role):
            print(line)
        return 0
    request = Request(
        operation=args.operation,
        role=args.role,
        mode=args.mode,
        dispatch_id=args.dispatch_id,
        explicit=args.explicit,
        write=args.write,
        data_class=args.data_class,
        recipient_class=args.recipient_class,
        cases_sha=args.cases_sha,
    )
    rows = read_score_rows(Path(args.scores)) if args.scores else []
    selection = select(dispatches, request, registry, rows, root)
    return _report(selection, args, request, registry, root)


if __name__ == "__main__":
    raise SystemExit(main())
