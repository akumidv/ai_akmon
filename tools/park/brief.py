#!/usr/bin/env python3
"""The brief and the report: check a stage's two records against their contracts.

A **brief** is one task contract (ADR 0034 D14 amended, design sessions-and-checkpoints §3.7): Goal, Sources,
Scope, Out of scope, Working shape, Decided, Open, Do, Done when, Report, as ``## `` sections in that order.
A **report** is what a stage returns: Files changed, Public signatures changed, Tests changed, Accept-when,
Decisions, Out-of-scope findings, Gates, Commit and For the orchestrator. The check refuses a record that
misses a section, and the contract's own rules besides:

- Scope names the path of the stage's checkpoint;
- every Source carries its status (accepted, proposed, landed, read) or its pin (``path@commit``), and its
  path exists from the project root;
- every Open item is ``D-<code>: <question> — <who answers> — <what the stage does until then>``;
- Do holds a numbered step;
- every gate in Done when — a bullet that opens with a backticked command — ends in ``→ <expected result>``;
- a report's Accept-when is a table with a status and a test column, and every out-of-scope finding names
  its route (later stage, separate task, rejected).

Every problem is one line; the command exits 1 when there is any. Reads only; stdlib-only, and nothing
happens at import time.

    akmon tool park/brief check-brief FILE [--root DIR]
    akmon tool park/brief check-report FILE [--root DIR]
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import park

from common import jsondata

_SECTION_PREFIX = "## "
_BULLET = re.compile(r"^[-*]\s+")
_CHECKPOINT_PATH = re.compile(r"checkpoint[^\n]*\.md", re.IGNORECASE)
_PIN = re.compile(r"^(.+)@[0-9a-f]{7,40}$")
_URL = re.compile(r"^https?://")
_OPEN_ITEM = re.compile(r"^(D-[A-Za-z0-9][A-Za-z0-9_-]*):\s*(.+)$")
_NUMBERED = re.compile(r"^[0-9]+[.)]\s+\S")
_ARROW = re.compile(r"(?:→|->)\s*[^\s`]")
_SEPARATOR_ROW = re.compile(r"^\|?\s*:?-{3,}")
_PART_SEPARATOR = " — "


class BriefError(park.ParkError):
    """A record that breaks its contract; ``problems`` holds one line for each break."""

    def __init__(self, problems: Sequence[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = tuple(problems)


def _texts() -> dict:
    """The tool's texts (``brief.json``), read on the call that needs them."""
    return jsondata.read(Path(__file__).parent / "brief.json")


def _problem(texts: Mapping, rule: str, **values: object) -> str:
    return jsondata.fill(texts["problems"][rule], {name: str(value) for name, value in values.items()})


def _sections(text: str) -> list[tuple[str, list[str]]]:
    """The ``## `` sections of ``text`` in file order, each with its non-blank lines."""
    found: list[tuple[str, list[str]]] = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith(_SECTION_PREFIX):
            found.append((line[len(_SECTION_PREFIX) :].strip(), []))
        elif found and line.strip():
            found[-1][1].append(line.rstrip())
    return found


def _present(sections: Sequence[tuple[str, list[str]]]) -> dict[str, list[str]]:
    """The non-empty sections by lower-cased name; a repeated heading counts once, the first."""
    present: dict[str, list[str]] = {}
    for name, lines in sections:
        if lines:
            present.setdefault(name.lower(), lines)
    return present


def _items(lines: Sequence[str]) -> list[str]:
    """The items of a section: one per line without its bullet; an indented line continues the item above."""
    items: list[str] = []
    for line in lines:
        if line[0] in " \t" and items:
            items[-1] = f"{items[-1]} {line.strip()}"
        else:
            items.append(_BULLET.sub("", line.strip()))
    return items


def _is_none(items: Sequence[str], texts: Mapping) -> bool:
    return len(items) == 1 and items[0].rstrip(".").lower() in texts["none_words"]


def _missing(present: Mapping[str, list[str]], required: Sequence[str], texts: Mapping) -> list[str]:
    order = ", ".join(required)
    return [
        _problem(texts, "missing_section", name=name, order=order) for name in required if name.lower() not in present
    ]


def _out_of_order(sections: Sequence[tuple[str, list[str]]], required: Sequence[str], texts: Mapping) -> list[str]:
    ranks = {name.lower(): index for index, name in enumerate(required)}
    seen = [ranks[name.lower()] for name, lines in sections if lines and name.lower() in ranks]
    return [] if seen == sorted(seen) else [_problem(texts, "section_order", order=", ".join(required))]


def _source_problems(item: str, root: Path, texts: Mapping) -> list[str]:
    spelled = re.match(r"^`([^`]+)`", item)
    reference = (spelled.group(1) if spelled else item).split()[0]
    pin = _PIN.match(reference)
    path = pin.group(1) if pin else reference
    statuses = texts["source_statuses"]
    stated = any(re.search(rf"\b{re.escape(word)}\b", item.lower()) for word in statuses)
    problems = []
    if not pin and not stated:
        problems.append(_problem(texts, "source_status", source=reference, statuses=", ".join(statuses)))
    if _URL.match(path):
        return problems
    if path.startswith("/"):
        problems.append(_problem(texts, "source_absolute", source=reference))
    elif not (root / path).exists():
        problems.append(_problem(texts, "source_missing", source=reference, path=path))
    return problems


def _open_problems(item: str, texts: Mapping) -> list[str]:
    match = _OPEN_ITEM.match(item)
    if match is None:
        return [_problem(texts, "open_shape", item=item)]
    parts = [part.strip() for part in match.group(2).split(_PART_SEPARATOR)]
    if len(parts) < 2 or not parts[1]:  # noqa: PLR2004 — the question, who answers, the default
        return [_problem(texts, "open_default", code=match.group(1), part=texts["parts"]["who_and_default"])]
    if len(parts) < 3 or not parts[2]:  # noqa: PLR2004
        return [_problem(texts, "open_default", code=match.group(1), part=texts["parts"]["default"])]
    return []


def _gate_problems(item: str, texts: Mapping) -> list[str]:
    if not item.startswith("`") or _ARROW.search(item):
        return []
    return [_problem(texts, "gate_expected", gate=item)]


def _brief_section_problems(present: Mapping[str, list[str]], root: Path, texts: Mapping) -> list[str]:
    names = texts["sections"]
    problems: list[str] = []
    scope = present.get(names["scope"].lower())
    if scope is not None and not _CHECKPOINT_PATH.search("\n".join(scope)):
        problems.append(_problem(texts, "scope_checkpoint"))
    for name, check in (
        (names["sources"], lambda item: _source_problems(item, root, texts)),
        (names["open"], lambda item: _open_problems(item, texts)),
        (names["done_when"], lambda item: _gate_problems(item, texts)),
    ):
        items = _items(present.get(name.lower(), []))
        if not _is_none(items, texts):
            problems.extend(problem for item in items for problem in check(item))
    steps = present.get(names["do"].lower())
    if steps is not None and not any(_NUMBERED.match(line.strip()) for line in steps):
        problems.append(_problem(texts, "do_numbered"))
    return problems


def check_brief(text: str, root: Path, texts: Mapping) -> None:
    """Refuse a brief that breaks the contract of design §3.7; ``root`` resolves its sources' paths.

    Raises:
        BriefError: one problem for each missing or empty section, misplaced order, source without its
            status or pin or whose path does not exist, Open item without its default, gate without its
            expected result, Scope without a checkpoint path, and Do without a numbered step.
    """
    required = texts["brief_sections"]
    sections = _sections(text)
    present = _present(sections)
    problems = _missing(present, required, texts)
    problems.extend(_out_of_order(sections, required, texts))
    problems.extend(_brief_section_problems(present, root, texts))
    if problems:
        raise BriefError(problems)


def _table_problem(lines: Sequence[str], texts: Mapping) -> list[str]:
    rows = [line.strip() for line in lines if line.strip().startswith("|")]
    separators = [index for index, row in enumerate(rows) if _SEPARATOR_ROW.match(row)]
    if separators and separators[0] > 0 and len(rows) > separators[0] + 1:
        header = rows[separators[0] - 1].lower()
        if all(column in header for column in texts["table_columns"]):
            return []
    return [_problem(texts, "report_table")]


def _route_problems(items: Sequence[str], texts: Mapping) -> list[str]:
    routes = "|".join(re.escape(route) for route in texts["routes"])
    pattern = re.compile(rf"\broute:\s*(?:{routes})", re.IGNORECASE)
    return [_problem(texts, "finding_route", item=item) for item in items if not pattern.search(item)]


def check_report(text: str, texts: Mapping) -> None:
    """Refuse a report that misses a section, its accept-when table or the route of a finding.

    Raises:
        BriefError: one problem for each missing or empty section, an Accept-when with no table of
            criteria with a status and a test column, and each out-of-scope finding with no route.
    """
    present = _present(_sections(text))
    problems = _missing(present, texts["report_sections"], texts)
    names = texts["sections"]
    criteria = present.get(names["accept_when"].lower())
    if criteria is not None:
        problems.extend(_table_problem(criteria, texts))
    findings = present.get(names["findings"].lower())
    if findings is not None:
        items = _items(findings)
        if not _is_none(items, texts):
            problems.extend(_route_problems(items, texts))
    if problems:
        raise BriefError(problems)


def _build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    common.add_argument("file", type=Path, help="The record to check.")
    common.add_argument("--root", "--project-root", dest="root", type=Path, help="Project root.")
    parser = argparse.ArgumentParser(description="Check a brief or a report against its contract.", allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check-brief", parents=[common], allow_abbrev=False)
    commands.add_parser("check-report", parents=[common], allow_abbrev=False)
    return parser


def _run(args: argparse.Namespace, texts: Mapping) -> int:
    root, notice = park.resolve_project_root(args.root)
    if notice:
        raise park.ParkError(notice)
    if args.root is not None and not root.is_dir():
        raise park.ParkError(jsondata.fill(texts["errors"]["no_project_root_dir"], {"path": str(root)}))
    try:
        text = args.file.read_text(encoding="utf-8")
    except OSError as exc:
        raise park.ParkError(
            jsondata.fill(texts["errors"]["unreadable"], {"path": str(args.file), "reason": exc.strerror or str(exc)})
        ) from exc
    kind = args.command.removeprefix("check-")
    try:
        if kind == "brief":
            check_brief(text, root, texts)
        else:
            check_report(text, texts)
    except BriefError as exc:
        for problem in exc.problems:
            line = jsondata.fill(texts["errors"]["refused"], {"path": str(args.file), "problem": problem})
            print(f"error: {line}", file=sys.stderr)
        return 1
    print(jsondata.fill(texts["ok"][kind], {"path": str(args.file)}))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point; a refused record is one stderr line per problem and exit 1."""
    args = _build_parser().parse_args(argv)
    texts = _texts()
    try:
        return _run(args, texts)
    except park.ParkError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
