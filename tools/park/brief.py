#!/usr/bin/env python3
"""The brief and the report: check a stage's two records against their contracts.

A **brief** is one task contract (ADR 0034 D14 amended, design sessions-and-checkpoints §3.7): Goal, Sources,
Scope, Out of scope, Working shape, Decided, Open, Do, Done when, Report, as ``## `` sections in that order.
A **report** is what a stage returns: Files changed, Public signatures changed, Tests changed, Accept-when,
Decisions, Out-of-scope findings, Gates, Commit and For the orchestrator. The check refuses a record that
misses a section, and the contract's own rules besides:

- Scope names the path of the stage's checkpoint, and names no path outside the project and its worktrees
  (design [places-of-work](../../docs/design/work-orchestration/places-of-work.md) §2, §6);
- every Source carries its status (accepted, proposed, landed, read) or its pin (``path@commit``), and its
  path exists from the project root;
- every Open item is ``D-<code>: <question> — <who answers> — <what the stage does until then>``;
- Do holds a numbered step;
- every gate in Done when — a bullet that opens with a backticked command — ends in ``→ <expected result>``;
- a report's Accept-when is a table with a status and a test column, and every out-of-scope finding names
  its route (later stage, separate task, rejected).

A brief's rules are the ``brief`` mode of the shared contract check, ``tools/tasks/task_check.py``: ``park`` and
``task`` run one code path, and the contract's texts live in ``tools/tasks/task_check.json``.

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
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tasks"))

import park
import task_check
import task_model

from common import jsondata

_SEPARATOR_ROW = re.compile(r"^\|?\s*:?-{3,}")


class BriefError(park.ParkError):
    """A record that breaks its contract; ``problems`` holds one line for each break."""

    def __init__(self, problems: Sequence[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = tuple(problems)


def _texts() -> dict:
    """The tool's texts (``brief.json``) and the shared contract's under ``contract``, read per call."""
    return {**jsondata.read(Path(__file__).parent / "brief.json"), "contract": task_check.contract_texts()}


def _problem(texts: Mapping, rule: str, **values: object) -> str:
    return jsondata.fill(texts["problems"][rule], {name: str(value) for name, value in values.items()})


def _missing(present: Mapping[str, object], required: Sequence[str], texts: Mapping) -> list[str]:
    order = ", ".join(required)
    return [
        _problem(texts, "missing_section", name=name, order=order) for name in required if name.lower() not in present
    ]


def check_brief(text: str, root: Path, texts: Mapping) -> None:
    """Refuse a brief that breaks the contract of design §3.7; ``root`` resolves its sources' paths.

    The rules live in the shared contract check (``tools/tasks/task_check.py``), run in its ``brief`` mode.

    Raises:
        BriefError: one problem for each missing or empty section, misplaced order, source without its
            status or pin or whose path does not exist, Open item without its default, gate without its
            expected result, Scope without a checkpoint path or naming a path outside the project's
            trees, and Do without a numbered step.
    """
    try:
        task_check.check(task_model.parse_sections(text), "brief", task_check.CheckContext(root), texts["contract"])
    except task_check.ContractError as exc:
        raise BriefError(exc.problems) from exc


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
    present = task_check.present_sections(task_model.parse_sections(text))
    problems = _missing(present, texts["report_sections"], texts)
    names = texts["sections"]
    criteria = present.get(names["accept_when"].lower())
    if criteria is not None:
        problems.extend(_table_problem(criteria, texts))
    findings = present.get(names["findings"].lower())
    if findings is not None:
        items = task_check.section_items(findings)
        if not task_check.is_none(items, texts["contract"]):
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
