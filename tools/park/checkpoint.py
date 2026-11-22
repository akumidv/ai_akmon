#!/usr/bin/env python3
"""The session checkpoint: write, read and continue the one record a session keeps of where it works.

A checkpoint is the **session's** record (ADR 0034 D14, design sessions-and-checkpoints §3.2, §3.3). It is
one Markdown file: a machine header in the park note's own format (``---`` fences, ``key: value`` lines,
read by ``park``'s header parser) and a body of five sections only — Goal, Decisions, Open, Next, Continue —
capped at 60 content lines. It is rewritten, never appended; what git knows (changed paths, commits) and
any date are refused, not stored.

Where it lives, resolved through the main checkout like every ergon, so a session in a job worktree writes
where the orchestrator reads:

- a session holding a unit: ``<dev root>/.ergon/<ergon>/sessions/<session>.md``;
- a session holding none: ``<dev root>/.ergon/sessions/<session>.md`` with ``unit: —``;
- never ``.local/``: rows are local data, a checkpoint is a record of work.

One session writes its own file (``--writer`` must be the header's session) and has one live file. Taking a
unit of another ergon is a *move*: the new file is written with ``parent:`` the old file's path, and the old
one is rewritten once as ``state: moved`` with ``next:`` the new path. A new session continues the chain with
``continue``, which prints the parent's Continue prompt and writes the new session's checkpoint with
``parent:`` set.

    akmon tool park/checkpoint write --writer SESSION [--file FILE]     # the text is read from stdin otherwise
    akmon tool park/checkpoint read SESSION
    akmon tool park/checkpoint continue PARENT --session SESSION --harness H [--model M --role R --style S
        --actor A --worktree W --branch B --base C]

Stdlib-only, and nothing happens at import time: tools run before a virtual environment exists.
"""

from __future__ import annotations

import argparse
import dataclasses
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

# The tree root, so the shared ``common`` package resolves, and the park folder, whose header parser, ergon
# finder and atomic writer this module reuses (the way ``tools/spec.py`` reaches them).
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import park

from common import jsondata
from common.project_root import ergon_root, git_common_root

_SESSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_UNIT_RE = re.compile(r"^(?:[A-Z][0-9]+|_T[0-9]+)(?:\.[0-9]+)?$")
_ERGON_PART_RE = re.compile(r"^((?:[A-Z][0-9]+|_T[0-9]+))")
_FENCE = "---"
_SECTION_PREFIX = "## "
_TITLE_PREFIX = "# "
_PARENT_OPTIONAL = ("model", "role", "style", "actor", "parent", "worktree", "branch", "base", "brief", "report")


class CheckpointError(park.ParkError):
    """A failure the command line reports as one line on stderr with exit 1."""


@dataclass(frozen=True)
class CheckpointHeader:
    """The machine header of a checkpoint; an unset optional field is the empty marker ``—``."""

    session: str
    harness: str
    unit: str
    state: str
    next_action: str
    model: str = "—"
    role: str = "—"
    style: str = "—"
    actor: str = "—"
    parent: str = "—"
    worktree: str = "—"
    branch: str = "—"
    base: str = "—"
    brief: str = "—"
    report: str = "—"


@dataclass(frozen=True)
class CheckpointBody:
    """The five sections, in their order; an empty tuple is a section with nothing in it."""

    goal: str
    decisions: tuple[str, ...] = ()
    open_codes: tuple[str, ...] = ()
    next_steps: tuple[str, ...] = ()
    continue_prompt: tuple[str, ...] = ()


@dataclass(frozen=True)
class Checkpoint:
    """A checkpoint: its header and its body."""

    header: CheckpointHeader
    body: CheckpointBody


def _texts() -> dict:
    """The tool's texts (``checkpoint.json``), read on the call that needs them."""
    return jsondata.read(Path(__file__).parent / "checkpoint.json")


def _error(texts: Mapping, code: str, **values: object) -> CheckpointError:
    return CheckpointError(jsondata.fill(texts["errors"][code], {name: str(value) for name, value in values.items()}))


# --------------------------------------------------------------------------------------
# the file: parsed into the types and rendered from them
# --------------------------------------------------------------------------------------


def _refuse_fact_fields(lines: Sequence[str], source: str, texts: Mapping) -> None:
    """Refuse a header field that holds a git fact or a date, naming it (R1.3)."""
    for line in lines:
        key = line.partition(":")[0]
        if key in texts["git_fields"]:
            raise _error(texts, "field_git", path=source, key=key)
        if key in texts["date_fields"] or key.endswith(tuple(texts["date_suffixes"])):
            raise _error(texts, "field_date", path=source, key=key)


def _header_values(lines: Sequence[str], source: str, texts: Mapping) -> dict[str, str]:
    _refuse_fact_fields(lines, source, texts)
    spec = park.HeaderSpec(order=tuple(texts["header_order"]))
    values = park._header_values(lines, source, park._texts(), spec)
    scalars: dict[str, str] = {}
    for key, value in values.items():
        assert isinstance(value, str)  # noqa: S101 — the spec declares no list key
        if value != value.strip():
            raise _error(texts, "bad_value", path=source, key=key)
        scalars[key] = value or texts["empty_value"]
    for key in texts["required"]:
        if key not in values or not values[key]:
            raise _error(texts, "missing_field", path=source, key=key)
    return scalars


def _check_header(header: CheckpointHeader, source: str, texts: Mapping) -> None:
    if not _SESSION_RE.match(header.session):
        raise _error(texts, "bad_session", value=header.session)
    if header.unit != texts["empty_value"] and not _UNIT_RE.match(header.unit):
        raise _error(texts, "bad_unit", path=source, value=header.unit)
    if header.state not in texts["states"]:
        raise _error(texts, "bad_state", path=source, value=header.state, states=", ".join(texts["states"]))
    parent = header.parent
    if parent != texts["empty_value"] and (parent.startswith("/") or ".." in parent.split("/")):
        raise _error(texts, "bad_parent", path=source, value=parent)


def _parse_header(lines: Sequence[str], source: str, texts: Mapping) -> CheckpointHeader:
    values = _header_values(lines, source, texts)
    empty = texts["empty_value"]
    header = CheckpointHeader(
        session=values["session"],
        harness=values["harness"],
        unit=values["unit"],
        state=values["state"],
        next_action=values["next"],
        **{key: values.get(key, empty) for key in _PARENT_OPTIONAL},
    )
    _check_header(header, source, texts)
    return header


def _split_sections(rest: str, source: str, texts: Mapping) -> list[tuple[str, list[str]]]:
    sections: list[tuple[str, list[str]]] = []
    for line in rest.split("\n"):
        if line.startswith(_SECTION_PREFIX):
            sections.append((line[len(_SECTION_PREFIX) :].strip(), []))
        elif sections:
            sections[-1][1].append(line.rstrip())
        elif line.strip() and not line.startswith(_TITLE_PREFIX):
            raise _error(texts, "body_stray", path=source, sections=", ".join(texts["sections"]))
    return sections


def _trimmed(lines: Sequence[str], texts: Mapping) -> tuple[str, ...]:
    """The lines of a section without the blank edges; the none marker alone is an empty section."""
    start, end = 0, len(lines)
    while start < end and not lines[start]:
        start += 1
    while end > start and not lines[end - 1]:
        end -= 1
    kept = tuple(lines[start:end])
    return () if kept == (texts["none_marker"],) else kept


def _check_cap(contents: Mapping[str, tuple[str, ...]], source: str, texts: Mapping) -> None:
    """Refuse a body over its cap, naming the sections that hold more than an even share of it (R1.4)."""
    counts = {name: sum(1 for line in lines if line) for name, lines in contents.items()}
    total = sum(counts.values())
    cap = texts["body_cap"]
    if total <= cap:
        return
    share = cap // len(texts["sections"])
    over = [f"{name} ({count})" for name, count in sorted(counts.items(), key=lambda item: -item[1]) if count > share]
    raise _error(texts, "body_cap", path=source, lines=total, cap=cap, over=", ".join(over))


def _parse_body(rest: str, source: str, texts: Mapping) -> CheckpointBody:
    sections = _split_sections(rest, source, texts)
    expected = list(texts["sections"])
    names = [name for name, _lines in sections]
    for name in names:
        if name not in expected:
            raise _error(texts, "body_section", path=source, name=name, sections=", ".join(expected))
    if names != expected:
        raise _error(texts, "body_order", path=source, found=", ".join(names) or "none", sections=", ".join(expected))
    contents = {name: _trimmed(lines, texts) for name, lines in sections}
    goal = contents[expected[0]]
    if len(goal) != 1 or not goal[0].strip():
        raise _error(texts, "body_goal", path=source)
    _check_cap(contents, source, texts)
    return CheckpointBody(
        goal=goal[0],
        decisions=contents[expected[1]],
        open_codes=contents[expected[2]],
        next_steps=contents[expected[3]],
        continue_prompt=contents[expected[4]],
    )


def parse_checkpoint(text: str, source: str, texts: Mapping) -> Checkpoint:
    """The checkpoint a file holds; ``source`` names it in the error.

    Raises:
        CheckpointError: no header, an unknown, repeated, git-fact or date field, a missing required one,
            a bad value, a body that is not the five sections or is over its cap.
        park.ParkError: the header is malformed in the park note's own terms.
    """
    lines, rest = park._split_note(text.replace("\r\n", "\n"), source, park._texts())
    return Checkpoint(_parse_header(lines, source, texts), _parse_body(rest, source, texts))


def _header_lines(header: CheckpointHeader, texts: Mapping) -> list[str]:
    values = dataclasses.asdict(header)
    values["next"] = values.pop("next_action")
    return [f"{key}: {values[key]}" for key in texts["header_order"]]


def render_checkpoint(checkpoint: Checkpoint, texts: Mapping) -> str:
    """The file text of ``checkpoint``: the header, then the five sections, each in its order."""
    body = checkpoint.body
    contents = (
        (body.goal,),
        body.decisions,
        body.open_codes,
        body.next_steps,
        body.continue_prompt,
    )
    lines = [_FENCE, *_header_lines(checkpoint.header, texts), _FENCE, ""]
    lines.append(jsondata.fill(texts["title"], {"session": checkpoint.header.session}))
    lines.append("")
    for heading, content in zip(texts["sections"], contents, strict=True):
        lines.extend([f"{_SECTION_PREFIX}{heading}", "", *(content or (texts["none_marker"],)), ""])
    return "\n".join(lines).rstrip("\n") + "\n"


# --------------------------------------------------------------------------------------
# where the files live
# --------------------------------------------------------------------------------------


def _relative(path: Path, root: Path) -> str:
    """``path`` from the main checkout, so every session names one file the same way."""
    main = git_common_root(root) or root
    return path.relative_to(main).as_posix() if path.is_relative_to(main) else str(path)


def checkpoint_path(root: Path, unit: str, session: str, texts: Mapping) -> Path:
    """The file of ``session`` holding ``unit``: beside the unit's ergon, or in the ad-hoc folder."""
    folder = ergon_root(root) / "sessions"
    if unit != texts["empty_value"]:
        match = _ERGON_PART_RE.match(unit)
        assert match is not None  # noqa: S101 — a header's unit passed _check_header
        folder = park.find_ergon(root, match.group(1), park._texts()) / "sessions"
    return folder / f"{session}.md"


def session_files(root: Path, session: str) -> list[Path]:
    """Every checkpoint file of ``session``, in the ad-hoc folder and in each live ergon, in that order."""
    ergon = ergon_root(root)
    folders = [ergon / "sessions", *(ergon / name / "sessions" for name in park._ergon_names(root))]
    return [folder / f"{session}.md" for folder in folders if (folder / f"{session}.md").is_file()]


def _read_file(path: Path, root: Path, texts: Mapping) -> Checkpoint:
    try:
        return parse_checkpoint(path.read_text(encoding="utf-8"), _relative(path, root), texts)
    except park.ParkError as exc:
        raise _error(texts, "unreadable", path=_relative(path, root), reason=exc) from exc


def _check_session(session: str, texts: Mapping) -> None:
    if not _SESSION_RE.match(session):
        raise _error(texts, "bad_session", value=session)


# --------------------------------------------------------------------------------------
# write, read, continue
# --------------------------------------------------------------------------------------


def _moved(old: Checkpoint, target_path: str, texts: Mapping) -> Checkpoint:
    header = dataclasses.replace(old.header, state=texts["moved_state"], next_action=target_path)
    return dataclasses.replace(old, header=header)


def write_checkpoint(text: str, writer: str, root: Path, texts: Mapping) -> Path:
    """Validate ``text`` as the checkpoint of session ``writer`` and place it; the path it landed at.

    The file is rendered from the parsed types, so what is stored is canonical. A live file of the same
    session elsewhere is moved when ``text``'s ``parent:`` names it (it is rewritten as ``moved``, in the same
    write), and refused otherwise.

    Raises:
        CheckpointError: the text fails ``parse_checkpoint``; ``writer`` is not its session; the session
            already has a live file elsewhere and ``parent:`` does not name it.
    """
    checkpoint = parse_checkpoint(text, "<input>", texts)
    header = checkpoint.header
    if header.session != writer:
        raise _error(texts, "one_writer", writer=writer, session=header.session)
    target = checkpoint_path(root, header.unit, header.session, texts)
    live = [
        (path, held)
        for path in session_files(root, header.session)
        if path != target and (held := _read_file(path, root, texts)).header.state in texts["live_states"]
    ]
    writes: list[tuple[Path, str]] = []
    if live and header.state in texts["live_states"]:
        paths = ", ".join(_relative(path, root) for path, _held in live)
        if len(live) > 1 or header.parent != paths:
            raise _error(texts, "second_live", session=header.session, paths=paths)
        old_path, old = live[0]
        writes.append((old_path, render_checkpoint(_moved(old, _relative(target, root), texts), texts)))
    writes.append((target, render_checkpoint(checkpoint, texts)))
    for path, _written in writes:
        path.parent.mkdir(parents=True, exist_ok=True)
    park.write_files(writes)
    return target


def read_checkpoint(root: Path, session: str, texts: Mapping) -> tuple[Path, Checkpoint]:
    """The live checkpoint of ``session`` (or its only one) and the path it was read from.

    Raises:
        CheckpointError: the session has none, or several with no single live one.
    """
    _check_session(session, texts)
    found = [(path, _read_file(path, root, texts)) for path in session_files(root, session)]
    live = [item for item in found if item[1].header.state in texts["live_states"]]
    if len(live) == 1 or (not live and len(found) == 1):
        return (live or found)[0]
    if not found:
        raise _error(texts, "no_checkpoint", session=session, ergon=_relative(ergon_root(root), root))
    paths = ", ".join(_relative(path, root) for path, _held in found)
    raise _error(texts, "several", session=session, live=len(live), paths=paths)


def continue_checkpoint(parent_session: str, header: CheckpointHeader, root: Path, texts: Mapping) -> tuple[Path, str]:
    """Write the new session's checkpoint under the parent's unit; the path and the parent's Continue prompt.

    ``header`` carries the new session's own facts (session, harness, model and so on); its unit, parent,
    state and next are set here from the parent.

    Raises:
        CheckpointError: the new session names itself, or the parent has no Continue prompt.
    """
    if header.session == parent_session:
        raise _error(texts, "self_parent", session=parent_session)
    parent_path, parent = read_checkpoint(root, parent_session, texts)
    parent_text = _relative(parent_path, root)
    if not parent.body.continue_prompt:
        raise _error(texts, "no_continue", session=parent_session, path=parent_text)
    step = jsondata.fill(texts["continue"]["next"], {"path": parent_text})
    own = dataclasses.replace(
        header, unit=parent.header.unit, parent=parent_text, state=texts["working_state"], next_action=step
    )
    own_path = _relative(checkpoint_path(root, own.unit, own.session, texts), root)
    prompt = jsondata.fill(
        texts["continue"]["prompt"], {"session": own.session, "path": own_path, "parent": parent_text}
    )
    body = CheckpointBody(goal=parent.body.goal, next_steps=(step,), continue_prompt=(prompt,))
    path = write_checkpoint(render_checkpoint(Checkpoint(own, body), texts), own.session, root, texts)
    return path, "\n".join(parent.body.continue_prompt)


# --------------------------------------------------------------------------------------
# the command line
# --------------------------------------------------------------------------------------


def _build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    common.add_argument("--root", "--project-root", dest="root", type=Path, help="Project root.")
    parser = argparse.ArgumentParser(description="Write, read and continue a session checkpoint.", allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    write = commands.add_parser("write", parents=[common], allow_abbrev=False, help="Place a checkpoint text.")
    write.add_argument("--writer", required=True, help="The session that writes; it must be the text's session.")
    write.add_argument("--file", type=Path, help="Read the text from this file instead of standard input.")
    read = commands.add_parser("read", parents=[common], allow_abbrev=False, help="Print a session's checkpoint.")
    read.add_argument("session")
    cont = commands.add_parser("continue", parents=[common], allow_abbrev=False, help="Continue another session.")
    cont.add_argument("parent")
    cont.add_argument("--session", required=True)
    cont.add_argument("--harness", required=True)
    for key in ("model", "role", "style", "actor", "worktree", "branch", "base"):
        cont.add_argument(f"--{key}", default="—")
    return parser


def _root_of(args: argparse.Namespace, texts: Mapping) -> Path:
    root, notice = park.resolve_project_root(args.root)
    if notice:
        raise CheckpointError(notice)
    if args.root is not None and not root.is_dir():
        raise _error(texts, "no_project_root_dir", path=root)
    return root


def _input_text(args: argparse.Namespace, texts: Mapping) -> str:
    if args.file is not None:
        return args.file.read_text(encoding="utf-8")
    if sys.stdin.isatty():
        raise _error(texts, "no_input")
    return sys.stdin.read()


def _run(args: argparse.Namespace, texts: Mapping) -> int:
    root = _root_of(args, texts)
    if args.command == "write":
        print(_relative(write_checkpoint(_input_text(args, texts), args.writer, root, texts), root))
    elif args.command == "read":
        _path, checkpoint = read_checkpoint(root, args.session, texts)
        sys.stdout.write(render_checkpoint(checkpoint, texts))
    else:
        header = CheckpointHeader(
            session=args.session,
            harness=args.harness,
            unit="—",
            state="working",
            next_action="—",
            **{key: getattr(args, key) for key in ("model", "role", "style", "actor", "worktree", "branch", "base")},
        )
        _path, prompt = continue_checkpoint(args.parent, header, root, texts)
        print(prompt)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point; a failure is one stderr line and exit 1."""
    args = _build_parser().parse_args(argv)
    texts = _texts()
    try:
        return _run(args, texts)
    except park.ParkError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
