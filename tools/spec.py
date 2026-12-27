#!/usr/bin/env python3
"""The specification check ``spec check``, an athlos's ``spec show`` and ``spec land``, and ``spec show --test``.

Reads every specification the project's record names (``[spec] paths``, default
``docs/specs/**/*.spec.md``) and the ergon plans under ``<dev root>/.ergon/``, and fails on every rule
of the notation (``docs/design/work-orchestration/spec-notation.md`` §4 to §8, specification R1 to R9):

- a requirement with no scenario, a scenario with no test reference;
- a checked step whose test does not exist (a ``live M<n>`` whose measurement row is missing included);
- an athlos's ``R`` steps and the scenarios that belong to it by their tags differ, or the summary table
  disagrees with the tags, or a specification names an athlos no plan declares;
- a step is checked in a specification that is not ``accepted`` or ``landed``; a ``landed`` one keeps a
  marker or a scenario without an existing test; a marker does not parse;
- an ``accepted`` or ``landed`` specification keeps an ``[OPEN D-…]`` marker;
- a test reference is an absolute path, or a bare file name where the record names no ``[test] root``;
- a file name is used twice;
- a delta (``<subject>.<id>.delta.spec.md``) has no ``landed`` specification beside it, is ``landed`` itself,
  adds a number its specification or another open delta of it holds, or changes one its specification lacks;
- an ``ADDED`` requirement of a specification, not of a delta, names no ground (``[spec] require_ground``);
- a requirement's heading carries no name (``### R<n>-<name> — …``), or a name of the wrong form, or one another
  requirement of its specification or its delta files carries (R15);
- a step or a citation (``<spec>#R<n>[.<m>]-<name>`` in a Markdown file of the tree) writes a name its requirement
  does not carry, the token resolved by the longest known name; code spans, fenced blocks and the dev root's
  ``reviews/``, ``experiments/`` and ``archive/`` are not read, and a citation of an unknown specification warns.

``show --test <file>::<name>`` prints every scenario that names the test, with its requirement, the ground,
the athloses and the design; none found exits 1.

``check --base [REF]`` also fails a test that a landed requirement's scenario names, changed or deleted since REF
(default: the merge base with the target branch), while no requirement tagged with the branch's athlos marks the
requirement ``MODIFIED`` or ``REMOVED``; a Python test is compared by its function's source, any other by its file.
``pack <athlos>`` reads a job branch for the review before a carry: it fails an athlos that still holds a marker or
a delta file, a target branch that is not merged in, a commit touching the contract after the last landing commit,
a quote or an added number the target has moved, and carries each changed specification at the merge base, as
reviewed and at the head. An ADR block a specification rests on must be accepted once the specification is.

Where no ergon root exists the rules that read plans are skipped and one line names them. Every finding
is a ``common.findings`` envelope whose ``fix`` says what makes it pass; all texts live in ``spec.json`` so
the JavaScript twin shares them. Stdlib-only; only ``land --apply`` writes, and it never runs git.

    python3 tools/spec.py check [--root DIR] [--strict] [--base [REF]] [--target BRANCH]
    python3 tools/spec.py pack <athlos> [--root DIR] [--target BRANCH]
    python3 tools/spec.py show <athlos> [--root DIR]
    python3 tools/spec.py show --test <file>::<name> [--root DIR]
    python3 tools/spec.py verify <athlos> [--root DIR]
    python3 tools/spec.py land <athlos> [--apply] [--root DIR]
    python3 tools/spec.py rename <spec>#R<n> <name> [--apply] [--root DIR]

``show`` prints where each step of an athlos stands, derived and never stored: ``done`` (checked, its test
exists), ``failing`` (checked, its test is missing) or ``open`` (not checked); it does not run the tests.
``verify`` runs them: each ``unit`` test of the scenarios an athlos's steps name, through the project's runner,
``[test].runner`` of the record, one run per scenario, and prints each step's state — ``pass``, ``fail``,
``missing``, ``open`` or ``not run``.
``land`` previews the resolution of the markers tagged with an athlos, merges and deletes the athlos's delta
file, and with ``--apply`` writes it and prints the commit to make; it commits nothing. A requirement several
athloses share keeps its marker until the last of them lands, and the steps of a removed requirement leave
the athlos files with it, written through ``park``'s writer in the same set as the specifications. ``show`` prints
the athlos and each requirement as its token and then its title (``A9.1-demo — the demo``). ``rename`` previews,
and with ``--apply`` writes, a requirement's new name at its headings, its citations and its steps; it commits
nothing.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import errno
import functools
import os
import posixpath
import re
import shlex
import signal
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

# The tree root, so the shared ``common`` package resolves from the mounted tree and from a materialized
# copy alike, and the park folder, whose plan and athlos readers this check reuses (the way
# ``tasks/archive.py`` reaches ``common``).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent / "park"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import park
from spec_parse import (
    ATHLOS_PARTS,
    CODE_SPAN,
    DELTA_SUFFIX,
    DESIGN_LINK,
    MARKER,
    NAME_FORM,
    REQUIREMENT_BODY,
    REQUIREMENT_HEAD,
    TABLE_HEADER,
    Reference,
    Requirement,
    Scenario,
    Spec,
    SpecConfig,
    SpecError,
    display_path,
    is_delta_name,
    marker_is_valid,
    parse_athlos_groups,  # noqa: F401 — re-exported: callers read it here
    parse_requirement,
    parse_spec,
    read_config,
    record_path,
    requirement_token,
    resolve_name,
    scenario_athloses,
    scenario_id,
    spec_files,
    spec_texts,
    split_top_level,
    tagged_athloses,
    unaccepted_specs,  # noqa: F401 — re-exported: callers read it here
    visible_lines,
)

from common import findings, jsondata
from common.project_root import aitna_root, ergon_root, resolve_project_root
from common.record import RecordError

_MEASUREMENT_ID = re.compile(r"^M\d+$")
_STEP = re.compile(r"^(?:([\w.-]+)#)?(R\d+(?:\.\d+)?)(?:-(\S*))?(?![\w-])")
# a citation of another specification's requirement by its token: ``x#R2-keeps-ground``, ``x.spec.md#R2.1-keeps-ground``
_CITATION = re.compile(r"(?<![\w./#-])((?:[\w.-]+/)*[\w.-]+)#R(\d+)(?:\.(\d+))?-([a-z0-9]+(?:-[a-z0-9]+)*)")
_CITATION_SKIPPED = ("reviews", "experiments", "archive")  # under the dev root: point-in-time records (§4.3 rule 3)
_OTHER_SPEC = re.compile(r"([\w./-]+\.spec)(?:\.md)?(?:#|\s+)R(\d+)")
_PLACEHOLDER_ID = "M<n>"
_NO_HINT = "<the path from the project root>"
_ADR_BLOCK = re.compile(r"ADR[ -]?(\d+)/D(\d+)")
_ADR_STATUS = re.compile(r"(?m)^- \*\*Status:\*\*[ \t]*(.*(?:\n[ \t]+\S.*)*)")
_STATUS_FOR = re.compile(r"^Accepted\s+for\s+(.*)", re.DOTALL)
_STATUS_RANGE = re.compile(r"D?(\d+)\s*[\u2013-]\s*D?(\d+)")
_STATUS_BLOCK = re.compile(r"\bD(\d+)\b")
_ADR_DIR = "docs/adr"
_TASK_ID = re.compile(r"^([A-Z]|_T)(\d+)$")
_LOOSE_ID = re.compile(r"^(?:[A-Z]\d+|_T\d+)$")
_EXAMPLE_ATHLOS = "A90.1"
_RANGE_RUN = 3  # a run of this many consecutive requirements is written as a range


class SpecReferenceError(Exception):
    """A test reference's path breaks the project-root rule; ``rule`` names the finding, ``values`` fill it."""

    def __init__(self, rule: str, values: Mapping[str, str]) -> None:
        super().__init__(rule)
        self.rule = rule
        self.values = values


# --------------------------------------------------------------------------------------
# the data a specification parses into
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Step:
    """One step of an athlos file: its line, its state and, for an ``R`` step, the id and the name it names."""

    line: int
    text: str
    checked: bool
    spec: str
    scenario: str
    name: str = ""


@dataclass(frozen=True)
class AthlosSteps:
    """The steps of one athlos, read from its ``ATHLOS.md``, with its name (the file's ``name``) and its plan title."""

    athlos: str
    file: str
    steps: tuple[Step, ...]
    path: Path
    name: str = ""
    title: str = ""


@dataclass(frozen=True)
class Plans:
    """What the ergon plans say: every declared athlos, and the steps of the open ones that have a file."""

    declared: frozenset[str]
    athloses: tuple[AthlosSteps, ...]


class Report:
    """The findings of one run; ``add`` builds one from the stored text of a rule."""

    def __init__(self, texts: Mapping, root: Path) -> None:
        self.texts = texts
        self.root = root
        self.findings: list[findings.Finding] = []
        self._data = findings.read_findings_data()

    def add(self, rule: str, file: str, line: int = 0, **values: object) -> None:
        """Append the finding of ``rule`` against ``file`` (and ``line`` when known)."""
        stored = self.texts["rules"][rule]
        filled = {name: str(value) for name, value in values.items()}
        target = f"{file}:{line}" if file and line else file
        self.findings.append(
            findings.Finding(
                stored["severity"],
                f"spec.{rule}",
                jsondata.fill(stored["message"], filled),
                target,
                jsondata.fill(stored["fix"], filled),
                data=self._data,
            )
        )

    def display(self, path: Path) -> str:
        """``path`` from the project root, or as it is when it lies outside it (a main checkout's ergon)."""
        return display_path(path, self.root)


def _step_of(line: int, text: str, *, checked: bool) -> Step:
    match = _STEP.match(text)
    if match is None:
        return Step(line, text, checked, "", "")
    return Step(line, text, checked, match.group(1) or "", match.group(2), match.group(3) or "")


def _athlos_steps(athlos: str, path: Path, doc: park.AthlosDoc, report: Report, title: str = "") -> AthlosSteps:
    step_lines = [
        number
        for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), start=1)
        if line.strip().startswith((report.texts["step_unchecked"], report.texts["step_checked"]))
    ]
    if len(step_lines) != len(doc.steps):
        step_lines = [0] * len(doc.steps)
    steps = tuple(
        _step_of(number, text, checked=checked) for number, (text, checked) in zip(step_lines, doc.steps, strict=True)
    )
    return AthlosSteps(athlos, report.display(path), steps, path, doc.header.name, title)


def _read_athlos_file(ergon: Path, line: park.AthlosLine, park_texts: Mapping, report: Report) -> AthlosSteps | None:
    folder = park.athlos_folder(ergon, line.number)
    if folder is None:
        return None
    path = park.athlos_file_of(folder)
    try:
        doc = park.read_athlos_doc(path, park_texts)
    except park.ParkError as exc:
        report.add("plan-unreadable", report.display(path), reason=exc)
        return None
    return None if doc is None else _athlos_steps(line.id, path, doc, report, line.label)


def read_plans(project_root: Path, report: Report) -> Plans | None:
    """The plans of the ergons under the shared ergon root, or ``None`` when the project has no ergon root.

    Closed ergons only declare athloses (a landed specification names an archived one); the steps
    of an athlos with no ``ATHLOS.md`` yet are not read, since none exist to compare.
    """
    root = ergon_root(project_root)
    if not root.is_dir():
        return None
    park_texts = park._texts()
    declared: set[str] = set()
    athloses: list[AthlosSteps] = []
    for closed in (False, True):
        base = root / park._CLOSED_DIR if closed else root
        for name in park._ergon_names(project_root, closed=closed):
            try:
                plan = park.read_plan(base / name, park_texts)
            except park.ParkError as exc:
                report.add("plan-unreadable", report.display(base / name / "PLAN.md"), reason=exc)
                continue
            for line in plan.athlos if plan else ():
                declared.add(line.id)
                found = None if closed else _read_athlos_file(base / name, line, park_texts, report)
                if found is not None:
                    athloses.append(found)
    return Plans(frozenset(declared), tuple(athloses))


# --------------------------------------------------------------------------------------
# test references
# --------------------------------------------------------------------------------------


def _suffix_hint(path: Path, project_root: Path) -> str:
    """The longest tail of an absolute ``path`` that exists under the project root, as the path to write."""
    parts = path.parts[1:]
    for start in range(len(parts)):
        if (project_root / Path(*parts[start:])).exists():
            return Path(*parts[start:]).as_posix()
    return _NO_HINT


def resolve_reference(path_text: str, project_root: Path, test_root: str) -> Path:
    """The file a reference's path names, written from the project root (D-A89-TESTREF (a)).

    Raises:
        SpecReferenceError: the path is absolute, or a bare file name where the record names no ``[test] root``.
    """
    path = Path(path_text)
    if path.is_absolute():
        try:
            hint = path.relative_to(project_root).as_posix()
        except ValueError:
            hint = _suffix_hint(path, project_root)
        raise SpecReferenceError("reference-absolute", {"path": path_text, "hint": hint})
    if "/" not in path_text:
        if not test_root:
            raise SpecReferenceError("reference-bare", {"path": path_text})
        return project_root / test_root / path_text
    return project_root / path


def _defines(text: str, name: str, suffix: str) -> bool:
    quoted = re.escape(name)
    if suffix == ".py":
        return re.search(rf"(?m)^\s*(?:(?:async\s+)?def|class)\s+{quoted}\b", text) is not None
    return re.search(rf"(?<![\w$]){quoted}(?![\w$])", text) is not None


def _missing_reason(path: Path, name: str) -> str:
    """Why the referenced test does not exist, or ``""`` when it does."""
    if not path.is_file():
        return "no such file"
    if name and not _defines(path.read_text(encoding="utf-8", errors="replace"), name, path.suffix):
        return f"{path.name} does not define {name}"
    return ""


def _has_measurement(measurements: str, identifier: str) -> bool:
    return re.search(rf"(?m)^(?:-\s+|\|\s*){re.escape(identifier)}(?!\d)", measurements) is not None


@dataclass(frozen=True)
class _Run:
    """Everything a check reads once at the entry: the root, the record's values, the specs, the plans."""

    root: Path
    config: SpecConfig
    specs: tuple[Spec, ...]
    plans: Plans | None
    measurements: str
    measurements_file: str
    report: Report


def _check_live(run: _Run, spec: Spec, scenario: Scenario, reference: Reference, *, enforce: bool) -> None:
    target = reference.target
    if _MEASUREMENT_ID.match(target):
        exists = _has_measurement(run.measurements, target)
    elif target in ("", _PLACEHOLDER_ID):
        exists = False
    else:
        run.report.add("reference-format", spec.path, scenario.line, id=scenario_id(scenario), reference=reference.raw)
        return
    if enforce and not exists:
        run.report.add(
            "live-row",
            spec.path,
            scenario.line,
            id=scenario_id(scenario),
            reference=reference.raw,
            measurements=run.measurements_file,
        )


def _check_reference(run: _Run, spec: Spec, scenario: Scenario, reference: Reference, *, enforce: bool) -> None:
    if reference.kind == "live":
        _check_live(run, spec, scenario, reference, enforce=enforce)
        return
    if reference.kind == "twin" and not reference.target:
        return  # the node twin; its existence is the pairing gate's
    path_text, _, rest = reference.target.partition("::")
    ident = scenario_id(scenario)
    if not path_text:
        run.report.add("reference-format", spec.path, scenario.line, id=ident, reference=reference.raw)
        return
    try:
        path = resolve_reference(path_text, run.root, run.config.test_root)
    except SpecReferenceError as exc:
        run.report.add(exc.rule, spec.path, scenario.line, id=ident, **exc.values)
        return
    name = rest.rpartition("::")[2] if reference.kind != "conf" else ""
    reason = _missing_reason(path, name) if enforce else ""
    if reason:
        run.report.add("test-missing", spec.path, scenario.line, id=ident, reference=reference.raw, why=reason)


# --------------------------------------------------------------------------------------
# the rules that read one specification
# --------------------------------------------------------------------------------------


def _is_delta(spec: Spec) -> bool:
    return is_delta_name(Path(spec.path).name)


def _landing(spec: Spec) -> str:
    """What landing ``spec`` names in a fix: its path, or ``A9.1 for x.spec.md`` for a delta.

    A fix never carries a delta's path: the one-sentence check reads its ``.A`` as a sentence break.
    """
    return f"{spec.delta} for {spec.subject}" if spec.delta else spec.path


def _where(spec: Spec) -> str:
    """Where a fix points in ``spec``: its path, or ``the A9.1 delta of x.spec.md`` for a delta."""
    return f"the {spec.delta} delta of {spec.subject}" if spec.delta else spec.path


def _check_stage(run: _Run, spec: Spec) -> None:
    if not spec.stage_line:
        run.report.add("stage-missing", spec.path)
    elif spec.stage not in run.report.texts["stages"]:
        run.report.add("stage-invalid", spec.path, spec.stage_line, stage=spec.stage)


def _check_marker(run: _Run, spec: Spec, requirement: Requirement) -> None:
    delta = _is_delta(spec)
    landed = spec.stage == "landed" and not delta
    if requirement.marker and not marker_is_valid(requirement.marker):
        run.report.add("marker", spec.path, requirement.line, number=requirement.number, marker=requirement.marker)
    elif requirement.marker == "ADDED" and not landed and not delta:
        rule = "ground-missing" if run.config.require_ground else "ground-waiting"
        run.report.add(rule, spec.path, requirement.line, number=requirement.number)
    elif requirement.marker and landed:
        run.report.add(
            "landed-marker", spec.path, requirement.line, number=requirement.number, marker=requirement.marker
        )
    elif not requirement.marker and (delta or spec.stage not in ("accepted", "landed")):
        # a requirement with no marker is landed, whatever the stage of a specification that other athloses
        # have not finished landing (design section 6.1, item 3); a delta is never landed, so each of its
        # requirements keeps its marker
        run.report.add("marker", spec.path, requirement.line, number=requirement.number, marker="(none)")


def _check_requirements(run: _Run, spec: Spec) -> None:
    with_scenario = {scenario.requirement for scenario in spec.scenarios}
    for requirement in spec.requirements:
        if requirement.malformed:
            run.report.add(
                "requirement-line", spec.path, requirement.line, number=requirement.number, text=requirement.text
            )
            continue
        _check_marker(run, spec, requirement)
        _check_requirement_name(run, spec, requirement)
        if requirement.athlos_error:
            run.report.add(
                "athlos-tag", spec.path, requirement.line, number=requirement.number, text=requirement.athlos_text
            )
        if requirement.number not in with_scenario:
            run.report.add("requirement-no-scenario", spec.path, requirement.line, number=requirement.number)


def _check_requirement_name(run: _Run, spec: Spec, requirement: Requirement) -> None:
    """A heading carries the requirement's name, 2 to 4 lowercase words joined by ``-`` (R15.1)."""
    values = {"number": requirement.number, "title": requirement.title}
    if not requirement.name:
        run.report.add("name-missing", spec.path, requirement.line, **values)
    elif not NAME_FORM.fullmatch(requirement.name):
        run.report.add("name-form", spec.path, requirement.line, name=requirement.name, **values)


def _check_scenarios(run: _Run, spec: Spec, checked: set[tuple[str, str]]) -> None:
    numbers = {requirement.number for requirement in spec.requirements}
    for scenario in spec.scenarios:
        ident = scenario_id(scenario)
        if scenario.requirement not in numbers:
            run.report.add("scenario-orphan", spec.path, scenario.line, id=ident, number=scenario.requirement)
        elif not scenario_athloses(spec, scenario):
            run.report.add("scenario-athlos", spec.path, scenario.line, id=ident, number=scenario.requirement)
        if not scenario.references:
            run.report.add("scenario-no-test", spec.path, scenario.line, id=ident)
        enforce = spec.stage == "landed" or (spec.path, ident) in checked
        for reference in scenario.references:
            _check_reference(run, spec, scenario, reference, enforce=enforce)


def _requirement_text(numbers: Iterable[int]) -> str:
    """Requirement numbers as ``R1, R3`` with a run of three or more as a range; ``—`` for none."""
    ordered = sorted(set(numbers))
    pieces: list[str] = []
    index = 0
    while index < len(ordered):
        end = index
        while end + 1 < len(ordered) and ordered[end + 1] == ordered[end] + 1:
            end += 1
        if end - index + 1 >= _RANGE_RUN:
            pieces.append(f"R{ordered[index]}\u2013R{ordered[end]}")
        else:
            pieces.extend(f"R{number}" for number in ordered[index : end + 1])
        index = end + 1
    return ", ".join(pieces) or "—"


def _athlos_key(athlos: str) -> tuple[str, int, int]:
    """The sort key of an athlos id: its task's letter, the task's number and the athlos's number, as numbers.

    ``A9.1`` sorts before ``A9.10`` and ``A9.10`` before ``A10.1``; a string that is no athlos id sorts by itself.
    """
    match = ATHLOS_PARTS.match(athlos)
    task = _TASK_ID.match(match.group(1)) if match else None
    if match is None or task is None:
        return (athlos, 0, 0)
    return (task.group(1), int(task.group(2)), int(match.group(2)))


def _athlos_requirements(spec: Spec) -> dict[str, set[int]]:
    """``athlos -> requirement numbers`` derived from the scenarios' tags: what the summary table must say."""
    derived: dict[str, set[int]] = {}
    for scenario in spec.scenarios:
        for athlos in scenario_athloses(spec, scenario):
            derived.setdefault(athlos, set()).add(scenario.requirement)
    return derived


def _check_table(run: _Run, spec: Spec) -> None:
    derived = _athlos_requirements(spec)
    if not spec.table_line:
        if derived and not _is_delta(spec):
            first = min(derived, key=_athlos_key)
            run.report.add("table-missing", spec.path, athlos=first, derived=_requirement_text(derived[first]))
        return
    listed = {row.athlos: row for row in spec.table}
    last_line = max((row.line for row in spec.table), default=spec.table_line)
    for athlos in sorted(set(derived) | set(listed), key=_athlos_key):
        wanted, row = derived.get(athlos, set()), listed.get(athlos)
        if row is not None and row.requirements == wanted:
            continue
        if row is None and not wanted:
            continue
        run.report.add(
            "table",
            spec.path,
            row.line if row else last_line,
            athlos=athlos,
            listed=_requirement_text(row.requirements) if row else "no row",
            derived=_requirement_text(wanted),
        )


def _check_open(run: _Run, spec: Spec) -> None:
    rule = "open-marker" if spec.stage in ("accepted", "landed") else "open-listed"
    for line, code in spec.opens:
        run.report.add(rule, spec.path, line, code=code, stage=spec.stage)


def _check_modified(run: _Run, spec: Spec) -> None:
    if spec.stage == "landed":
        return
    by_stem = {other.stem: other for other in run.specs if other is not spec}
    for requirement in spec.requirements:
        if not requirement.marker.startswith("MODIFIED"):
            continue
        for match in _OTHER_SPEC.finditer(requirement.marker):
            other = by_stem.get(Path(match.group(1)).name)
            number = int(match.group(2))
            if other is not None and any(item.number == number for item in other.requirements):
                run.report.add(
                    "stale",
                    spec.path,
                    requirement.line,
                    number=number,
                    other=other.path,
                    spec=spec.path,
                    landing=_landing(spec),
                )


def _check_names(run: _Run) -> None:
    """A file name used by two specifications fails, naming both: the check finds one by its name (R7.3)."""
    first: dict[str, str] = {}
    for spec in run.specs:
        name = Path(spec.path).name
        if name in first:
            run.report.add("name-twice", spec.path, name=name, first=first[name], path=spec.path)
        else:
            first[name] = spec.path


def _family_key(spec: Spec) -> tuple[str, str]:
    """A specification and its delta files share one key: their folder and the specification's stem."""
    return (posixpath.dirname(spec.path), spec.family)


def _subject(spec: Spec) -> str:
    """The name a citation gives the specification of ``spec``: ``x`` for ``x.spec.md`` and its deltas."""
    return spec.family.removesuffix(".spec")


def _named(requirement: Requirement) -> bool:
    return bool(NAME_FORM.fullmatch(requirement.name))


def _family_names(specs: Iterable[Spec]) -> dict[tuple[str, str], dict[int, set[str]]]:
    """``family key -> requirement number -> its names``: a delta that renames adds one while it is open (§4.3)."""
    names: dict[tuple[str, str], dict[int, set[str]]] = {}
    for spec in specs:
        for requirement in spec.requirements:
            if _named(requirement):
                names.setdefault(_family_key(spec), {}).setdefault(requirement.number, set()).add(requirement.name)
    return names


def _check_requirement_names(run: _Run) -> None:
    """A name two requirements of one specification and its delta files carry fails, naming both (R15.2).

    A delta's requirement that keeps its number (``MODIFIED``) keeps its name: one number, one name, no clash.
    """
    seen: dict[tuple[str, str, str], tuple[int, str]] = {}
    for spec in sorted(run.specs, key=lambda item: (_family_key(item), bool(item.delta), item.path)):
        for requirement in spec.requirements:
            if not _named(requirement):
                continue
            key = (*_family_key(spec), requirement.name)
            first = seen.setdefault(key, (requirement.number, spec.path))
            if first[0] != requirement.number:
                run.report.add(
                    "requirement-name-twice",
                    spec.path,
                    requirement.line,
                    name=requirement.name,
                    number=requirement.number,
                    path=spec.path,
                    other_number=first[0],
                    other=first[1],
                    subject=_subject(spec),
                )


def _added_numbers(spec: Spec) -> set[int]:
    return {requirement.number for requirement in spec.requirements if requirement.marker.startswith("ADDED")}


def _status_accepts(status: str, block: int) -> bool:
    """Whether an ADR's ``Status`` text accepts decision block ``D<block>``.

    ``Accepted`` (alone, or followed by anything but ``for``) accepts every block; ``Accepted for **D01-D19**``
    accepts the blocks its first sentence lists, singly or as a range; any other status accepts none.
    """
    text = " ".join(status.split())
    listed = _STATUS_FOR.match(text)
    if listed is None:
        return re.match(r"Accepted\b", text) is not None
    sentence = re.split(r"\.\s|\.$", listed.group(1))[0]
    ranges = [(int(low), int(high)) for low, high in _STATUS_RANGE.findall(sentence)]
    singles = [int(found) for found in _STATUS_BLOCK.findall(sentence)]
    return block in singles or any(low <= block <= high for low, high in ranges)


def _adr_refusal(run: _Run, adr: str, block: int) -> tuple[str, str]:
    """``(why, file)`` when ADR ``adr`` does not accept ``D<block>``, ``("", file)`` when it does or is not asked."""
    folder = run.root / _ADR_DIR
    found = sorted(folder.glob(f"{adr}-*.md"))
    if not found:
        return f"no {_ADR_DIR}/{adr}-*.md file holds it", f"{_ADR_DIR}/{adr}-<name>.md"
    shown = found[0].relative_to(run.root).as_posix()
    held = _ADR_STATUS.search(found[0].read_text(encoding="utf-8", errors="replace"))
    if held is None:
        return f"{shown} states no Status", shown
    if _status_accepts(held.group(1), block):
        return "", shown
    return f"the Status of {shown} does not accept it", shown


def _check_ground_stage(run: _Run, spec: Spec) -> None:
    """An ``accepted`` or ``landed`` specification never runs ahead of the ADR block it rests on (R13).

    A project with no ``docs/adr`` folder has no ADR to read, and a ``proposed`` specification may wait for one.
    """
    if spec.stage not in ("accepted", "landed") or not (run.root / _ADR_DIR).is_dir():
        return
    for requirement in spec.requirements:
        for written, block in _ADR_BLOCK.findall(requirement.ground):
            adr = written.zfill(4)
            why, shown = _adr_refusal(run, adr, int(block))
            if why:
                name = f"ADR {adr}/D{int(block):02d}"
                run.report.add(
                    "ground-block",
                    spec.path,
                    requirement.line,
                    number=requirement.number,
                    block=name,
                    why=why,
                    adr=shown,
                    stage=spec.stage,
                    where=_where(spec),
                )


def _delta_name_example(name: str) -> str:
    """The delta file name to write instead of ``name``: its subject and an athlos id, such as ``x.A9.1.delta.spec.md``.

    A name that carries an ergon or task id alone (``x.A9.delta.spec.md``) keeps it and gains the athlos number.
    """
    subject, _, last = name.removesuffix(DELTA_SUFFIX).rpartition(".")
    if not subject:
        return f"{last}.{_EXAMPLE_ATHLOS}{DELTA_SUFFIX}"
    athlos = f"{last}.1" if _LOOSE_ID.match(last) else _EXAMPLE_ATHLOS
    return f"{subject}.{athlos}{DELTA_SUFFIX}"


def _check_delta(run: _Run, spec: Spec) -> None:
    """The rules of a delta file (R8): its specification beside it and landed, its numbers, its own stage."""
    if not spec.delta:
        name = Path(spec.path).name
        run.report.add("delta-name", spec.path, name=name, example=_delta_name_example(name))
        return
    if spec.stage == "landed":
        run.report.add("delta-landed", spec.path, spec.stage_line)
    base_path = (Path(spec.path).parent / spec.subject).as_posix()
    base = next((other for other in run.specs if other.path == base_path), None)
    if base is None:
        run.report.add("delta-spec-missing", spec.path, spec=base_path)
        return
    if base.stage != "landed":
        run.report.add("delta-spec-unlanded", spec.path, spec=base.path, stage=base.stage or "without a stage")
    deltas = [other for other in run.specs if other.delta and other.subject == spec.subject and other.path != base.path]
    deltas = [other for other in deltas if Path(other.path).parent == Path(spec.path).parent]
    held = {requirement.number for requirement in base.requirements}
    next_free = max(held | {number for other in deltas for number in _added_numbers(other)} | {0}) + 1
    order = (_athlos_key(spec.delta), spec.path)
    earlier = sorted(
        (other for other in deltas if (_athlos_key(other.delta), other.path) < order),
        key=lambda other: (_athlos_key(other.delta), other.path),
    )
    for requirement in spec.requirements:
        number = requirement.number
        if requirement.marker.startswith("ADDED"):
            if number in held or number <= max(held, default=0):
                other_path, holds = base.path, f"R{number} or a higher number"
            else:
                other_path = next((other.path for other in earlier if number in _added_numbers(other)), "")
                holds = f"R{number}"
            if other_path:
                run.report.add(
                    "delta-number",
                    spec.path,
                    requirement.line,
                    number=number,
                    other=other_path,
                    path=spec.path,
                    holds=holds,
                    next=next_free,
                )
        elif requirement.marker.startswith(("MODIFIED", "REMOVED")) and number not in held:
            run.report.add("delta-change-unknown", spec.path, requirement.line, number=number, spec=base.path)


# --------------------------------------------------------------------------------------
# the rules that read plans
# --------------------------------------------------------------------------------------


def _belonging(run: _Run) -> dict[tuple[str, str], dict[str, Scenario]]:
    """``(spec path, athlos) -> {scenario id: scenario}`` for every scenario by its resolved athloses."""
    found: dict[tuple[str, str], dict[str, Scenario]] = {}
    for spec in run.specs:
        for scenario in spec.scenarios:
            for athlos in scenario_athloses(spec, scenario):
                found.setdefault((spec.path, athlos), {})[scenario_id(scenario)] = scenario
    return found


def _step_text(spec: Spec, ident: str, *, qualified: bool) -> str:
    return f"{spec.family}#{ident}" if qualified else ident


def _families(specs: Sequence[Spec]) -> list[str]:
    """The distinct families of ``specs`` in their order: a delta and its specification are one."""
    return list(dict.fromkeys(spec.family for spec in specs))


def _choices(step: Step, tagging: Sequence[Spec]) -> str:
    """The qualified ids an ambiguous step may be written as, one per family."""
    return " or ".join(f'"{family}#{step.scenario}"' for family in _families(tagging))


def _step_matches(
    step: Step,
    athlos: str,
    tagging: Sequence[Spec],
    belonging: Mapping[tuple[str, str], Mapping[str, Scenario]],
) -> tuple[list[Spec], bool]:
    """The specifications whose scenario an ``R`` step names, and whether the id is ambiguous between two families.

    A delta and its specification are one family; within one, the delta's scenario is the one named (R8.1).
    """
    pool = [spec for spec in tagging if not step.spec or spec.family == step.spec]
    matches = [spec for spec in pool if step.scenario in belonging.get((spec.path, athlos), {})]
    if len(matches) > 1 and len(_families(matches)) == 1:
        matches = [spec for spec in matches if spec.delta] or matches
    return matches, not step.spec and len(_families(tagging)) > 1


def _requirement_number(ident: str) -> int:
    """The requirement number of a scenario id: ``R2.3`` is ``2``."""
    return int(ident[1:].partition(".")[0])


def _check_step_name(
    run: _Run,
    steps: AthlosSteps,
    step: Step,
    matches: Sequence[Spec],
) -> None:
    """A step's name, when written, is its requirement's (R15.5); a bare step is valid.

    ``matches`` are the specifications the step resolves in, empty when it is ambiguous: only one is read.
    """
    if len(matches) != 1:
        return
    spec = matches[0]
    number = _requirement_number(step.scenario)
    known = (
        _family_names(item for item in run.specs if _family_key(item) == _family_key(spec))
        .get(_family_key(spec), {})
        .get(number, set())
    )
    if not step.name or not known or resolve_name(step.name, known):
        return
    own = next((item.name for item in spec.requirements if item.number == number and _named(item)), min(known))
    prefix = f"{step.spec}#" if step.spec else ""
    run.report.add(
        "step-name",
        steps.file,
        step.line,
        step=step.text,
        athlos=steps.athlos,
        id=step.scenario,
        token=f"{prefix}{step.scenario}-{own}",
    )


def _check_one_athlos(
    run: _Run,
    steps: AthlosSteps,
    tagging: Sequence[Spec],
    belonging: Mapping[tuple[str, str], Mapping[str, Scenario]],
    checked: set[tuple[str, str]],
) -> None:
    athlos, covered = steps.athlos, set()
    families = _families(tagging)
    for step in steps.steps:
        if not step.scenario:
            continue  # free text (R3.6)
        matches, ambiguous = _step_matches(step, athlos, tagging, belonging)
        if ambiguous:
            choices = _choices(step, tagging)
            run.report.add("step-ambiguous", steps.file, step.line, step=step.text, athlos=athlos, choices=choices)
        elif not matches:
            run.report.add("step-unknown", steps.file, step.line, step=step.text, athlos=athlos)
        covered.update((spec.path, step.scenario) for spec in matches)
        _check_step_name(run, steps, step, [] if ambiguous else matches)
        if step.checked and len(matches) == 1 and not ambiguous:
            checked.add((matches[0].path, step.scenario))
            if matches[0].stage not in ("accepted", "landed"):
                run.report.add(
                    "step-unaccepted",
                    steps.file,
                    step.line,
                    step=step.text,
                    athlos=athlos,
                    spec=matches[0].path,
                    where=_where(matches[0]),
                    stage=matches[0].stage or "without a stage",
                )
    for spec in tagging:
        for ident, scenario in belonging.get((spec.path, athlos), {}).items():
            if (spec.path, ident) not in covered:
                run.report.add(
                    "step-missing",
                    spec.path,
                    scenario.line,
                    id=ident,
                    athlos=athlos,
                    athlos_file=steps.file,
                    step=_step_text(spec, ident, qualified=len(families) > 1),
                )


def _check_plans(run: _Run) -> set[tuple[str, str]]:
    """Run the rules that read plans; return the ``(spec path, scenario id)`` pairs whose step is checked."""
    checked: set[tuple[str, str]] = set()
    if run.plans is None:
        run.report.add("plans-skipped", "", root=run.report.display(ergon_root(run.root)))
        return checked
    tagging: dict[str, list[Spec]] = {}
    for spec in run.specs:
        for athlos, line in tagged_athloses(spec).items():
            tagging.setdefault(athlos, []).append(spec)
            if athlos not in run.plans.declared:
                run.report.add("athlos-unknown", spec.path, line, athlos=athlos)
    belonging = _belonging(run)
    for steps in run.plans.athloses:
        _check_one_athlos(run, steps, tagging.get(steps.athlos, []), belonging, checked)
    return checked


# --------------------------------------------------------------------------------------
# citations: a requirement's token written in prose (R15.3)
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Citation:
    """One citation ``<subject>#R<n>[.<m>]-<name>`` in a Markdown file, outside code spans and fenced blocks.

    ``prefix`` is the subject as written (``x``, ``x.spec.md``, ``docs/specs/x.spec.md``), ``subject`` the
    specification it names (``x``), ``sub`` the scenario part (``.3`` or ``""``), ``start`` and ``end`` the
    columns of the name.
    """

    path: Path
    line: int
    prefix: str
    subject: str
    number: int
    sub: str
    name: str
    start: int
    end: int

    @property
    def written(self) -> str:
        """The citation as written."""
        return f"{self.prefix}#R{self.number}{self.sub}-{self.name}"


def citation_files(project_root: Path) -> list[Path]:
    """The Markdown files whose citations the check reads, sorted by their path from the project root.

    The project tree without hidden folders (``.git``, ``.ergon``, ``.worktrees``), ``node_modules`` and the dev
    root's point-in-time records — ``reviews/``, ``experiments/``, ``archive/`` (§4.3 rule 3).
    """
    dev = aitna_root(project_root).resolve()
    skipped = {dev / name for name in _CITATION_SKIPPED}
    found: list[Path] = []
    for folder, folders, files in os.walk(project_root):
        here = Path(folder)
        folders[:] = sorted(
            name
            for name in folders
            if not name.startswith(".") and name != "node_modules" and (here / name).resolve() not in skipped
        )
        found.extend(here / name for name in files if name.endswith(".md"))
    return sorted(found, key=lambda path: path.relative_to(project_root).as_posix())


def _prose_matches(pattern: re.Pattern[str], line: str) -> list[re.Match[str]]:
    """The matches of ``pattern`` in ``line`` that start outside its code spans (examples are not checked)."""
    spans = [found.span() for found in CODE_SPAN.finditer(line)]
    return [found for found in pattern.finditer(line) if not any(low <= found.start() < high for low, high in spans)]


def citations(path: Path, text: str) -> list[Citation]:
    """Every citation of ``text``, the file at ``path``, outside code spans and fenced blocks, in order."""
    found: list[Citation] = []
    for number, line in visible_lines(text):
        for match in _prose_matches(_CITATION, line):
            prefix = match.group(1)
            subject = Path(prefix).name.removesuffix(".md").removesuffix(".spec")
            sub = f".{match.group(3)}" if match.group(3) else ""
            start, end = match.span(4)
            found.append(Citation(path, number, prefix, subject, int(match.group(2)), sub, match.group(4), start, end))
    return found


@dataclass(frozen=True)
class _Known:
    """What the specifications hold for citations: numbers and names by subject, and each number's own name."""

    numbers: Mapping[str, set[int]]
    names: Mapping[tuple[str, int], set[str]]
    own: Mapping[tuple[str, int], str]


def _known(specs: Iterable[Spec]) -> _Known:
    numbers: dict[str, set[int]] = {}
    names: dict[tuple[str, int], set[str]] = {}
    own: dict[tuple[str, int], str] = {}
    for spec in sorted(specs, key=lambda item: (bool(item.delta), item.path)):
        subject = _subject(spec)
        for requirement in spec.requirements:
            numbers.setdefault(subject, set()).add(requirement.number)
            if _named(requirement):
                names.setdefault((subject, requirement.number), set()).add(requirement.name)
                own.setdefault((subject, requirement.number), requirement.name)
    return _Known(numbers, names, own)


def _check_citations(run: _Run) -> None:
    """A citation whose name is not its requirement's fails; one of an unknown specification is a warning (R15.3)."""
    known = _known(run.specs)
    for path in citation_files(run.root):
        shown = run.report.display(path)
        for citation in citations(path, path.read_text(encoding="utf-8", errors="replace")):
            key = (citation.subject, citation.number)
            if citation.subject not in known.numbers:
                why = f"no specification the record names is {citation.subject}"
                run.report.add("citation-unknown", shown, citation.line, citation=citation.written, why=why)
            elif citation.number not in known.numbers[citation.subject]:
                why = f"{citation.subject} holds no R{citation.number}"
                run.report.add("citation-unknown", shown, citation.line, citation=citation.written, why=why)
            elif key in known.names and not resolve_name(citation.name, known.names[key]):
                token = f"{citation.prefix}#R{citation.number}{citation.sub}-{known.own[key]}"
                run.report.add(
                    "citation-name",
                    shown,
                    citation.line,
                    citation=citation.written,
                    number=citation.number,
                    subject=citation.subject,
                    name=known.own[key],
                    token=token,
                )


# --------------------------------------------------------------------------------------
# show: where each step of an athlos stands
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class StepState:
    """One step of an athlos as ``show`` prints it: its label, its derived state and, when failing, why.

    ``requirement`` is the line of the requirement its scenario belongs to, its token and then its title
    (``R2-keeps-ground — Title``), or ``""`` for a free-text step or one that names no single scenario.
    """

    step: str
    state: str
    reason: str = ""
    requirement: str = ""


def _scenario_problem(run: _Run, spec: Spec, scenario: Scenario) -> str:
    """Why the test of ``scenario`` is not there, in the check's own words, or ``""`` when it is."""
    if not scenario.references:
        return run.report.texts["show"]["reasons"]["no_test"]
    scratch = Report(run.report.texts, run.root)
    probe = replace(run, report=scratch)
    for reference in scenario.references:
        _check_reference(probe, spec, scenario, reference, enforce=True)
    problems = [item.message for item in scratch.findings if item.severity == "error"]
    return problems[0] if problems else ""


def _step_state(
    run: _Run,
    steps: AthlosSteps,
    step: Step,
    tagging: Sequence[Spec],
    belonging: Mapping[tuple[str, str], Mapping[str, Scenario]],
) -> StepState:
    """The derived state of one step (D-A89-STATE (a)): checked with its test there is ``done``, never stored."""
    show_texts = run.report.texts["show"]
    states, reasons = show_texts["state"], show_texts["reasons"]
    if not step.scenario:
        return StepState(step.text, states["done" if step.checked else "open"])
    named = f"{step.scenario}-{step.name}" if step.name else step.scenario
    label = f"{step.spec}#{named}" if step.spec else named
    matches, ambiguous = _step_matches(step, steps.athlos, tagging, belonging)
    if ambiguous:
        choices = _choices(step, tagging)
        reason = jsondata.fill(reasons["ambiguous"], {"athlos": steps.athlos, "choices": choices})
        return StepState(label, states["failing"], reason)
    if len(matches) != 1:
        return StepState(label, states["failing"], jsondata.fill(reasons["no_scenario"], {"athlos": steps.athlos}))
    spec = matches[0]
    number = _requirement_number(step.scenario)
    requirement = next((item for item in spec.requirements if item.number == number), None)
    heading = _title_line(show_texts, requirement_token(requirement), requirement.title) if requirement else ""
    if not step.checked:
        return StepState(label, states["open"], requirement=heading)
    if spec.stage not in ("accepted", "landed"):
        reason = jsondata.fill(reasons["unaccepted"], {"spec": spec.path, "stage": spec.stage or "without a stage"})
        return StepState(label, states["failing"], reason, heading)
    problem = _scenario_problem(run, spec, belonging[(spec.path, steps.athlos)][step.scenario])
    return StepState(label, states["failing" if problem else "done"], problem, heading)


def _title_line(show_texts: Mapping, token: str, title: str) -> str:
    """``<token> — <title>``, how the tools print a requirement and an athlos alike (§4.3 rule 5), or the token."""
    return jsondata.fill(show_texts["title_line"], {"token": token, "title": title}) if title else token


def athlos_token(athlos: str, name: str) -> str:
    """``A89.2-spec-carriers``, an athlos's token from its id and its file's name, or the id while it has no name."""
    return f"{athlos}-{name}" if name else athlos


def _show_run(project_root: Path, texts: Mapping, athlos: str) -> tuple[_Run, AthlosSteps]:
    """The run and the steps of ``athlos``; raises ``SpecError`` when no open athlos has these steps."""
    report = Report(texts, project_root)
    run = _open_run(project_root, texts, report)
    found = [item for item in (run.plans.athloses if run.plans else ()) if item.athlos == athlos]
    if not found:
        raise SpecError(
            jsondata.fill(
                texts["errors"]["show_unknown"],
                {"athlos": athlos, "root": report.display(ergon_root(project_root))},
            )
        )
    return run, found[0]


def show_heading(project_root: Path, texts: Mapping, athlos: str) -> str:
    """The first line ``show`` prints: the athlos's token, then its plan line's title (``A9.1-demo — the demo``).

    Raises:
        RecordError: the project's record does not parse.
        SpecError: the record's values are unusable, or no open athlos has these steps.
    """
    _, steps = _show_run(project_root, texts, athlos)
    return _title_line(texts["show"], athlos_token(athlos, steps.name), steps.title)


def show(project_root: Path, texts: Mapping, athlos: str) -> list[StepState]:
    """The state of every step of ``athlos``, in the order of its ``ATHLOS.md``.

    A step is ``done`` when it is checked and its scenario's test exists, ``failing`` when it is checked and the
    test is missing, or it names no scenario, and ``open`` when it is not checked. The tests are not run: the
    project's runner owns that (design §5.2).

    Raises:
        RecordError: the project's record does not parse.
        SpecError: the record's values are unusable, or no open athlos has these steps.
    """
    run, steps = _show_run(project_root, texts, athlos)
    tagging = [spec for spec in run.specs if athlos in tagged_athloses(spec)]
    belonging = _belonging(run)
    return [_step_state(run, steps, step, tagging, belonging) for step in steps.steps]


def show_lines(states: Sequence[StepState], athlos: str, texts: Mapping, heading: str = "") -> list[str]:
    """The lines ``show`` prints: the athlos's heading, the steps, then one summary.

    Each requirement's line stands before its first step, and again wherever the requirement changes.
    """
    show_texts = texts["show"]
    lines = [heading] if heading else []
    shown = ""
    for item in states:
        if item.requirement and item.requirement != shown:
            lines.append(item.requirement)
            shown = item.requirement
        lines.append(
            jsondata.fill(
                show_texts["line_reason" if item.reason else "line"],
                {"step": item.step, "state": item.state, "reason": item.reason},
            )
        )
    counts = {name: sum(item.state == label for item in states) for name, label in show_texts["state"].items()}
    lines.append(jsondata.fill(show_texts["summary"], {"athlos": athlos, **counts}))
    return lines


# --------------------------------------------------------------------------------------
# verify: the unit tests of an athlos's scenarios, run through the project's runner
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class VerifyState:
    """One step of an athlos as ``verify`` reports it: its label, its state and, when there is one, why.

    ``requirement`` is the line of the requirement its scenario belongs to, as ``StepState`` carries it;
    ``checked`` says whether the step is checked, which decides whether a ``fail`` changes the exit. ``command``
    and ``output`` are the runner's command (``shlex.join``) and its captured output, shown under a ``fail``.
    """

    step: str
    state: str
    reason: str = ""
    requirement: str = ""
    checked: bool = False
    command: str = ""
    output: str = ""


def _kill_group(process: subprocess.Popen) -> None:
    """Kill every process of the run's own group; nothing left is the usual case.

    A process group is POSIX: on Windows only the runner itself is killed. A child that left the group on its own
    (``setsid``, a daemon) is out of reach of a group kill.
    """
    if os.name != "posix":
        process.kill()
        return
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)


def _subprocess_run(argv: Sequence[str], cwd: Path, timeout: int) -> subprocess.CompletedProcess[str]:
    """One scenario's run through the project's runner; the default ``run`` of ``verify``.

    The run starts in a process group of its own, and when it ends — by itself, by the time limit or by an
    interrupt — the whole group is killed, so a test a wrapper (``uv run``, ``npx``) started never outlives it.
    The output goes to one temporary file (stdout and stderr together), so a child that keeps the stream open
    never blocks the read.

    Raises:
        subprocess.TimeoutExpired: the run passed ``timeout`` seconds; everything it started is killed first.
        OSError: the runner could not start.
    """
    with tempfile.TemporaryFile() as output:
        process = subprocess.Popen(
            list(argv),
            cwd=cwd,
            stdout=output,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=os.name == "posix",
        )
        try:
            returncode = process.wait(timeout=timeout)
        finally:
            # An interrupt too: the terminal's Ctrl-C does not reach a group of its own.
            _kill_group(process)
            process.wait()
        output.seek(0)
        text = output.read().decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    return subprocess.CompletedProcess(list(argv), returncode, stdout=text, stderr=None)


def _run_target(reference: Reference, project_root: Path, test_root: str) -> str:
    """A ``unit`` reference's target as an argument to the runner: the path from the project root, ``::`` chain kept.

    A bare file name is joined with ``[test] root`` the way ``resolve_reference`` joins it.
    """
    path_text, separator, rest = reference.target.partition("::")
    path = resolve_reference(path_text, project_root, test_root)
    joined = path.relative_to(project_root).as_posix()
    return f"{joined}{separator}{rest}" if separator else joined


def _not_run_reason(run: _Run, scenario: Scenario) -> str:
    """Why a scenario no ``unit`` test runs: one clause per reference kind, joined by ``"; "``."""
    reasons = run.report.texts["verify"]["reasons"]
    clauses: list[str] = []
    for reference in scenario.references:
        if reference.kind == "live":
            identifier = reference.target or _PLACEHOLDER_ID
            if _MEASUREMENT_ID.match(identifier) and _has_measurement(run.measurements, identifier):
                clauses.append(jsondata.fill(reasons["live_measured"], {"id": identifier}))
            else:
                clauses.append(
                    jsondata.fill(reasons["live_missing"], {"id": identifier, "measurements": run.measurements_file})
                )
        elif reference.kind == "conf":
            clauses.append(reasons["conf"])
        elif reference.kind == "twin":
            clauses.append(reasons["twin"])
    return "; ".join(clauses)


def _verify_step(
    run: _Run,
    steps: AthlosSteps,
    step: Step,
    tagging: Sequence[Spec],
    belonging: Mapping[tuple[str, str], Mapping[str, Scenario]],
) -> tuple[VerifyState, list[str] | None]:
    """The state of one step, and the ``unit`` targets to hand the runner when its scenario reaches one."""
    show_texts = run.report.texts["show"]
    verify_texts = run.report.texts["verify"]
    states = verify_texts["state"]
    if not step.scenario:
        reason = verify_texts["reasons"]["free_text"]
        return VerifyState(step.text, states["not_run"], reason, checked=step.checked), None
    named = f"{step.scenario}-{step.name}" if step.name else step.scenario
    label = f"{step.spec}#{named}" if step.spec else named
    matches, ambiguous = _step_matches(step, steps.athlos, tagging, belonging)
    if ambiguous:
        choices = _choices(step, tagging)
        reason = jsondata.fill(show_texts["reasons"]["ambiguous"], {"athlos": steps.athlos, "choices": choices})
        return VerifyState(label, states["not_run"], reason, checked=step.checked), None
    if len(matches) != 1:
        reason = jsondata.fill(show_texts["reasons"]["no_scenario"], {"athlos": steps.athlos})
        return VerifyState(label, states["not_run"], reason, checked=step.checked), None
    spec = matches[0]
    scenario = belonging[(spec.path, steps.athlos)][step.scenario]
    number = _requirement_number(step.scenario)
    requirement = next((item for item in spec.requirements if item.number == number), None)
    heading = _title_line(show_texts, requirement_token(requirement), requirement.title) if requirement else ""
    units = [reference for reference in scenario.references if reference.kind == "unit"]
    if not units:
        reason = _not_run_reason(run, scenario) or show_texts["reasons"]["no_test"]
        return VerifyState(label, states["not_run"], reason, heading, step.checked), None
    problem = _scenario_problem(run, spec, scenario)
    if problem:
        state = states["missing"] if step.checked else states["open"]
        return VerifyState(label, state, problem, heading, step.checked), None
    targets = [_run_target(reference, run.root, run.config.test_root) for reference in units]
    return VerifyState(label, states["pass"], "", heading, step.checked), targets


def _run_one(run: Callable, argv: list[str], root: Path, verify_texts: Mapping) -> tuple[str, str, str, str]:
    """One scenario's run: ``(state, reason, command, output)``, its timeout and start failure named."""
    command = shlex.join(argv)
    try:
        done = run(argv, root, verify_texts["timeout_s"])
    except subprocess.TimeoutExpired:
        reason = jsondata.fill(verify_texts["reasons"]["timed_out"], {"timeout": str(verify_texts["timeout_s"])})
        return verify_texts["state"]["fail"], reason, command, ""
    except OSError as exc:
        reason = jsondata.fill(
            verify_texts["reasons"]["no_program"],
            {"program": argv[0] if argv else "", "code": errno.errorcode[exc.errno] if exc.errno else str(exc)},
        )
        return verify_texts["state"]["fail"], reason, command, ""
    if done.returncode == 0:
        return verify_texts["state"]["pass"], "", command, ""
    if done.returncode < 0:
        reason = jsondata.fill(verify_texts["reasons"]["killed"], {"signal": str(-done.returncode)})
        return verify_texts["state"]["fail"], reason, command, done.stdout or ""
    # stderr is merged into stdout (subprocess.STDOUT), so ``done.stderr`` is None and says nothing
    return verify_texts["state"]["fail"], "", command, done.stdout or ""


def _tail(output: str, count: int) -> list[str]:
    """The last ``count`` lines of ``output``, trailing blank lines dropped."""
    lines = output.split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    return lines[-count:] if count else []


def verify(project_root: Path, texts: Mapping, athlos: str, run: Callable = _subprocess_run) -> list[VerifyState]:
    """The state of every step of ``athlos``, its ``unit`` tests run through the project's runner (design §5.2).

    ``[test].runner`` of the record, split with ``shlex.split``, carries each scenario's ``unit`` targets as
    arguments; one run per scenario in the project root, a run over ``verify.timeout_s`` is killed and fails.
    A step that names no scenario, an ambiguous one, one whose scenario has no ``unit`` reference, one whose
    test does not exist and a step whose scenario passes are ``not run``, ``missing``, ``open`` and ``pass``
    respectively; only a checked ``fail`` or ``missing`` changes the exit.

    Raises:
        RecordError: the project's record does not parse.
        SpecError: the record's values are unusable, no open athlos has these steps, or the athlos has a
            scenario to run and the record names no ``[test].runner`` or one that cannot be read.
    """
    loaded, steps = _show_run(project_root, texts, athlos)
    verify_texts = texts["verify"]
    tagging = [spec for spec in loaded.specs if athlos in tagged_athloses(spec)]
    belonging = _belonging(loaded)
    states: list[VerifyState] = []
    plans: list[tuple[int, list[str]]] = []
    for step in steps.steps:
        state, targets = _verify_step(loaded, steps, step, tagging, belonging)
        if targets is not None:
            plans.append((len(states), targets))
        states.append(state)
    record = display_path(record_path(project_root), project_root)
    words: list[str] = []
    if plans:  # the runner is read once, before any run, and only when a scenario reaches one
        try:
            words = shlex.split(loaded.config.runner)
        except ValueError as exc:
            raise SpecError(
                jsondata.fill(
                    texts["errors"]["runner_unparsable"],
                    {"record": record, "runner": loaded.config.runner, "why": exc},
                )
            ) from exc
        if not words:  # a runner of no words is no runner
            raise SpecError(jsondata.fill(texts["errors"]["verify_no_runner"], {"record": record}))
    for position, targets in plans:
        state, reason, command, output = _run_one(run, [*words, *targets], loaded.root, verify_texts)
        states[position] = replace(states[position], state=state, reason=reason, command=command, output=output)
    return states


def verify_lines(states: Sequence[VerifyState], athlos: str, texts: Mapping, heading: str = "") -> list[str]:
    """The lines ``verify`` prints: the athlos's heading, the steps, a ``fail``'s command and output tail, the summary.

    Each requirement's line stands before its first step, and again wherever the requirement changes, as
    ``show_lines`` prints it.
    """
    verify_texts = texts["verify"]
    lines = [heading] if heading else []
    shown = ""
    for item in states:
        if item.requirement and item.requirement != shown:
            lines.append(item.requirement)
            shown = item.requirement
        lines.append(
            jsondata.fill(
                verify_texts["line_reason" if item.reason else "line"],
                {"step": item.step, "state": item.state, "reason": item.reason},
            )
        )
        if item.state == verify_texts["state"]["fail"] and item.command:
            lines.extend(f"    {line}" for line in [item.command, *_tail(item.output, verify_texts["tail_lines"])])
    counts = {name: sum(item.state == label for item in states) for name, label in verify_texts["state"].items()}
    lines.append(jsondata.fill(verify_texts["summary"], {"athlos": athlos, **counts}))
    return lines


# --------------------------------------------------------------------------------------
# the way back from a test
# --------------------------------------------------------------------------------------


_SHOWN_KINDS = ("unit", "twin", "conf")
_PARAMETER_ID = re.compile(r"\[.*\]$")


def _test_key(target: str, project_root: Path, test_root: str) -> tuple[str, str]:
    """A test reference's file, normalized from the project root, and its ``::`` chain (``""`` for none).

    A pytest parameter id (``test_a[case-1]``) is dropped: a scenario names the test, not one case of it.

    Raises:
        SpecReferenceError: the path breaks the project-root rule.
    """
    path_text, _, rest = target.partition("::")
    path = resolve_reference(path_text, project_root, test_root)
    return posixpath.normpath(path.relative_to(project_root).as_posix()), _PARAMETER_ID.sub("", rest)


def _names_test(key: tuple[str, str] | None, wanted: tuple[str, str]) -> bool:
    """Whether a reference's key names the wanted test: the same file and chain, or its name without a class."""
    if key is None or key[0] != wanted[0]:
        return False
    chain = key[1]
    if chain == wanted[1]:
        return True
    return bool(chain) and "::" not in chain and wanted[1].rpartition("::")[2] == chain


def _scenario_key(reference: Reference, project_root: Path, test_root: str) -> tuple[str, str] | None:
    if reference.kind not in _SHOWN_KINDS or not reference.target:
        return None
    try:
        return _test_key(reference.target, project_root, test_root)
    except SpecReferenceError:
        return None


def _design_path(spec: Spec) -> str:
    if not spec.design:
        return ""
    return posixpath.normpath(posixpath.join(posixpath.dirname(spec.path), spec.design))


def _shown(spec: Spec, scenario: Scenario, design: str, texts: Mapping) -> list[str]:
    """The lines ``show --test`` prints for one scenario: its id, its requirement, the ground, athloses, design."""
    requirement = next((item for item in spec.requirements if item.number == scenario.requirement), None)
    none = texts["none"]
    lines = (
        (
            "scenario",
            {"subject": spec.family.removesuffix(".spec"), "id": scenario_id(scenario), "title": scenario.title},
        ),
        (
            "requirement",
            {
                "token": requirement_token(requirement) if requirement else f"R{scenario.requirement}",
                "title": requirement.title if requirement else none,
            },
        ),
        ("ground", {"ground": (requirement.ground if requirement else "") or none}),
        ("athloses", {"athloses": (requirement.athlos_text if requirement else "") or none}),
        ("design", {"design": design or none}),
        ("specification", {"path": spec.path, "line": scenario.line}),
    )
    return [jsondata.fill(texts[key], {name: str(value) for name, value in values.items()}) for key, values in lines]


def show_test(project_root: Path, test: str, texts: Mapping) -> list[str]:
    """The lines of every scenario that names ``test`` (``<file>::<name>``, or a ``conf`` file), in file order.

    An empty list means no scenario names it. Raises:
        RecordError: the project's record does not parse.
        SpecError: the record's values are unusable, or ``test`` breaks the project-root rule.
    """
    config = read_config(project_root, texts)
    try:
        wanted = _test_key(test, project_root, config.test_root)
    except SpecReferenceError as exc:
        raise SpecError(_test_ref_error(test, exc, project_root, texts)) from exc
    specs = [
        parse_spec(path.relative_to(project_root).as_posix(), path.read_text(encoding="utf-8", errors="replace"))
        for path in spec_files(project_root, config, texts)
    ]
    by_path = {spec.path: spec for spec in specs}
    lines: list[str] = []
    for spec in specs:
        base = by_path.get(posixpath.join(posixpath.dirname(spec.path), spec.subject)) if spec.delta else None
        design = _design_path(base if base is not None and not spec.design else spec)
        for scenario in spec.scenarios:
            keys = [_scenario_key(reference, project_root, config.test_root) for reference in scenario.references]
            if any(_names_test(key, wanted) for key in keys):
                lines.extend(_shown(spec, scenario, design, texts["show"]))
    return lines


def _test_ref_error(test: str, exc: SpecReferenceError, project_root: Path, texts: Mapping) -> str:
    """The one-line error for a ``--test`` path that breaks the project-root rule, its hint a whole ``--test``."""
    values = {name: str(value) for name, value in exc.values.items()}
    if exc.rule == "reference-absolute":
        chain = test.partition("::")[2]
        if values["hint"] == _NO_HINT:
            return jsondata.fill(texts["errors"]["test_outside"], {"test": test, "root": str(project_root)})
        values["hint"] += f"::{chain}" if chain else ""
    why = jsondata.fill(texts["rules"][exc.rule]["fix"], values)
    return jsondata.fill(texts["errors"]["test_ref"], {"test": test, "why": why})


# --------------------------------------------------------------------------------------
# land: an athlos's requirements become the contract
# --------------------------------------------------------------------------------------

_SPEC_SUFFIX = ".spec.md"
_HEADING = re.compile(r"#{1,6}\s")
_FENCE = "```"
_STAGE_ACCEPTED = re.compile(r"Stage:\s*accepted")

_Segment = tuple[int, list[str]]  # (requirement number, its lines); number 0 is text between requirements


@dataclass(frozen=True)
class Landing:
    """What landing one athlos does: the lines that preview it, the files it writes and deletes, what blocks it."""

    athlos: str
    lines: tuple[str, ...]
    writes: tuple[tuple[Path, str], ...]
    deletes: tuple[Path, ...]
    blockers: tuple[str, ...]
    specs: tuple[str, ...]
    paths: tuple[str, ...]


def _segments(text: str) -> list[_Segment]:
    """``text`` as requirement blocks and the text between them; joining the lines with newlines gives ``text``."""
    segments: list[_Segment] = []
    number, current = 0, []
    fenced = False
    for line in text.split("\n"):
        fence = line.strip().startswith(_FENCE)
        fenced = fenced != fence
        head = None if fenced or fence else REQUIREMENT_HEAD.match(line)
        closes = not (fenced or fence) and number and (TABLE_HEADER.match(line) or _HEADING.match(line))
        if head or closes:
            segments.append((number, current))
            number, current = (int(head.group(1)) if head else 0), []
        current.append(line)
    segments.append((number, current))
    return [segment for segment in segments if segment[1]]


def _joined(segments: Sequence[_Segment]) -> str:
    return "\n".join(line for _, lines in segments for line in lines)


def _landed_head(lines: Sequence[str]) -> list[str]:
    """The lines of a requirement block with its heading cut to ``### R<n> — <title> · ground <decision> · <athloses>``.

    The ground stays (D-A89-LAND-GROUND (a), R14): ``ADDED (<decision>)`` becomes ``ground <decision>``; a line with
    no ground has none to keep.
    """
    head = REQUIREMENT_HEAD.match(lines[0])
    body = REQUIREMENT_BODY.match(head.group(3)) if head else None
    if head is None or body is None:
        return list(lines)
    requirement = parse_requirement(int(head.group(1)), 0, lines[0], head.group(3), head.group(2) or "")
    if not requirement.marker:
        return list(lines)
    ground = f" · ground {requirement.ground}" if requirement.ground else ""
    athloses = f" · {requirement.athlos_text}" if requirement.athlos_text else ""
    token = requirement_token(requirement)
    return [f"### {token} — {split_top_level(body.group(1))[0]}{ground}{athloses}", *lines[1:]]


def _blank_ended(lines: Sequence[str]) -> list[str]:
    """``lines`` ending with a blank line, so the block after it starts apart."""
    return list(lines) if lines[-1] == "" else [*lines, ""]


def _marker_kind(marker: str) -> str:
    """``ADDED``, ``MODIFIED`` or ``REMOVED``: the first word of a marker."""
    return marker.split(" ", 1)[0]


def _marker_statement(marker: str) -> str:
    """The statement a ``MODIFIED`` or ``REMOVED`` marker names, or ``""`` for ``ADDED``."""
    match = MARKER.match(marker)
    return (match.group(2) or "") if match and match.group(1) != "ADDED" else ""


def _tagged_with(spec: Spec, requirement: Requirement, athlos: str) -> bool:
    """Whether ``requirement`` is the athlos's own: in its heading's groups or through one of its scenarios (R6.11)."""
    return any(athlos in group for group in requirement.groups) or any(
        athlos in scenario_athloses(spec, scenario)
        for scenario in spec.scenarios
        if scenario.requirement == requirement.number
    )


def _position_of(segments: Sequence[_Segment], number: int) -> int:
    return next(index for index, (held, _) in enumerate(segments) if held == number)


def _insertion_index(segments: Sequence[_Segment], number: int) -> int:
    """Where the block of ``number`` goes so the blocks stay in number order."""
    before = [index for index, (held, _) in enumerate(segments) if 0 < held < number]
    if before:
        return before[-1] + 1
    after = [index for index, (held, _) in enumerate(segments) if held > number]
    return after[0] if after else len(segments)


def _table_descriptions(text: str) -> dict[str, str]:
    """``athlos -> the first cell of its row`` in the summary table of ``text``."""
    lines = text.split("\n")
    return {row.athlos: lines[row.line - 1].split("|")[1].strip() for row in parse_spec("", text).table}


def _table_rewritten(text: str, descriptions: Mapping[str, str]) -> str:
    """``text`` with its summary table following the tags: a row that differs is rewritten, a new athlos is added."""
    parsed = parse_spec("", text)
    if not parsed.table_line:
        return text
    derived = _athlos_requirements(parsed)
    rows = {row.line: row for row in parsed.table}
    added = sorted(set(derived) - {row.athlos for row in parsed.table}, key=_athlos_key)
    out: list[str] = []
    for number, line in enumerate(text.split("\n"), start=1):
        row = rows.get(number)
        if row is None or row.requirements == derived.get(row.athlos, frozenset()):
            out.append(line)  # a row that already says what the tags say keeps its bytes
        elif row.athlos in derived:
            cells = line.split("|")
            cells[2] = f" {_requirement_text(derived[row.athlos])} "
            out.append("|".join(cells))
        if number == max(rows, default=0):
            out.extend(f"| {descriptions.get(a, a)} | {_requirement_text(derived[a])} |" for a in added)
    return "\n".join(out)


def _design_of(text: str, spec_path: Path, project_root: Path) -> str:
    """The design a specification's header links, from the project root; a sentence when it names none."""
    found = DESIGN_LINK.search(text.split("###", 1)[0])
    if found is None:
        return "the design of this specification"
    link = found.group(1).partition("#")[0]
    target = Path(os.path.normpath(spec_path.parent / link))
    try:
        return target.relative_to(os.path.normpath(project_root)).as_posix()
    except ValueError:
        return link


class _SpecLanding:
    """The landing of one athlos into one specification, built requirement by requirement."""

    def __init__(self, spec: Spec, text: str, athlos: str, texts: Mapping, finished: Callable[[str], bool]) -> None:
        self.spec = spec
        self.athlos = athlos
        self.texts = texts["land"]
        self.finished = finished
        self.segments = _segments(text)
        self.lines: list[str] = []
        self.blockers: list[str] = []
        self.follows: list[str] = []
        self.removed: set[int] = set()  # the numbers of the requirements that leave the file
        self.new_text = ""

    def _fill(self, key: str, **values: object) -> str:
        return jsondata.fill(self.texts[key], {name: str(value) for name, value in values.items()})

    def reason(self, key: str, **values: object) -> None:
        self.blockers.append(jsondata.fill(self.texts["reason"][key], {n: str(v) for n, v in values.items()}))

    def _resolved(self, requirement: int, marker: str, action: str, **values: object) -> None:
        said = jsondata.fill(self.texts["action"][action], {name: str(value) for name, value in values.items()})
        self.lines.append(self._fill("line", spec=self.spec.path, number=requirement, marker=marker, action=said))
        statement = _marker_statement(marker)
        if statement and not self._own_statement(statement):
            self.follows.append(
                self._fill("follow_statement", statement=statement, spec=self.spec.path, number=requirement)
            )

    def _own_statement(self, statement: str) -> bool:
        """Whether ``statement`` names this specification as its owner: it is changed in the file, nowhere else."""
        names = [Path(match.group(1)).name for match in _OTHER_SPEC.finditer(statement)]
        return bool(names) and all(name == self.spec.stem for name in names)

    def _waits_for(self, requirement: Requirement) -> list[str]:
        """The other athloses a shared requirement waits for: those its scenarios belong to that are not finished."""
        return _waiting_athloses(self.spec, requirement, self.athlos, self.finished)

    def resolve_in_file(self) -> None:
        """Resolve the markers of the requirements this specification tags with the athlos.

        A requirement several athloses share keeps its marker until the last of them lands (R6.11).
        """
        for requirement in self.spec.requirements:
            if not (requirement.marker and _tagged_with(self.spec, requirement, self.athlos)):
                continue
            waiting = self._waits_for(requirement)
            if waiting:
                self.lines.append(
                    self._fill(
                        "waits",
                        spec=self.spec.path,
                        number=requirement.number,
                        athloses=", ".join(waiting),
                        marker=requirement.marker,
                    )
                )
                continue
            index = _position_of(self.segments, requirement.number)
            if _marker_kind(requirement.marker) == "REMOVED":
                self.removed.add(requirement.number)
                del self.segments[index]
                self._resolved(requirement.number, requirement.marker, "removed")
            else:
                self.segments[index] = (requirement.number, _landed_head(self.segments[index][1]))
                self._resolved(requirement.number, requirement.marker, "marker_dropped")

    def merge_delta(self, delta: Spec, delta_text: str) -> None:
        """Take the requirements of the delta into their places in number order, markers resolved."""
        blocks = {number: lines for number, lines in _segments(delta_text) if number}
        name = Path(delta.path).name
        for requirement in sorted(delta.requirements, key=lambda item: item.number):
            number = requirement.number
            kind = _marker_kind(requirement.marker) if requirement.marker else "ADDED"
            marker = requirement.marker or kind
            held = {segment[0] for segment in self.segments}
            if kind == "ADDED" and number in held:
                free = max(held | {item.number for item in delta.requirements}) + 1
                self.reason("collision", delta=name, number=number, spec=self.spec.path, free=free)
            elif kind != "ADDED" and number not in held:
                self.reason("missing", delta=name, number=number, spec=self.spec.path)
            elif kind == "ADDED":
                index = _insertion_index(self.segments, number)
                self.segments.insert(index, (number, _blank_ended(_landed_head(blocks[number]))))
                self._resolved(number, marker, "merged_added", delta=name)
            elif kind == "REMOVED":
                self.removed.add(number)
                del self.segments[_position_of(self.segments, number)]
                self._resolved(number, marker, "merged_removed", delta=name)
            else:
                self.segments[_position_of(self.segments, number)] = (
                    number,
                    _blank_ended(_landed_head(blocks[number])),
                )
                self._resolved(number, marker, "merged_modified", delta=name, number=number)

    def finish(self, delta_text: str) -> None:
        """Set ``new_text``: the blocks as edited, the table following the tags, ``landed`` when no marker is left."""
        text = _table_rewritten(_joined(self.segments), _table_descriptions(delta_text))
        if text != _joined(self.segments):
            self.lines.append(self._fill("table", spec=self.spec.path))
        parsed = parse_spec(self.spec.path, text)
        left = [f"R{item.number}" for item in parsed.requirements if item.marker]
        if parsed.stage == "accepted" and not left:
            lines = text.split("\n")
            lines[parsed.stage_line - 1] = _STAGE_ACCEPTED.sub("Stage: landed", lines[parsed.stage_line - 1])
            text = "\n".join(lines)
            self.lines.append(self._fill("stage_landed", spec=self.spec.path, stage=parsed.stage))
        elif parsed.stage == "accepted":
            self.lines.append(self._fill("stage_stays", spec=self.spec.path, stage=parsed.stage, left=", ".join(left)))
        self.new_text = text


def _is_finished(project_root: Path, texts: Mapping, athlos: str) -> bool:
    """Whether every step of ``athlos`` is done; an athlos with no steps to read is not finished."""
    try:
        states = show(project_root, texts, athlos)
    except SpecError:
        return False
    return all(item.state == texts["show"]["state"]["done"] for item in states)


def _land_one(
    project_root: Path, pair: tuple[Spec, Spec | None], athlos: str, texts: Mapping, finished: Callable[[str], bool]
) -> _SpecLanding | None:
    """The landing of ``athlos`` into a specification and its delta, or ``None`` when neither has anything for it."""
    spec, delta = pair
    tagged = any(item.marker and _tagged_with(spec, item, athlos) for item in spec.requirements)
    if not tagged and delta is None:
        return None
    landing = _SpecLanding(spec, (project_root / spec.path).read_text(encoding="utf-8"), athlos, texts, finished)
    for held, allowed in ((spec, ("accepted", "landed")), (delta, ("accepted",))):
        if held is not None and held.stage not in allowed:
            landing.reason("unaccepted", spec=held.path, stage=held.stage or "without a stage")
    landing.resolve_in_file()
    delta_text = ""
    if delta is not None:
        delta_text = (project_root / delta.path).read_text(encoding="utf-8")
        landing.merge_delta(delta, delta_text)
    landing.finish(delta_text)
    return landing


def _step_blockers(project_root: Path, texts: Mapping, athlos: str) -> list[str]:
    """What keeps the athlos from landing: a step that is not done, or no steps to read at all."""
    reasons = texts["land"]["reason"]
    try:
        states = show(project_root, texts, athlos)
    except SpecError:
        return [reasons["unknown"]]
    done = texts["show"]["state"]["done"]
    pending = [item.step for item in states if item.state != done]
    return [jsondata.fill(reasons["steps"], {"steps": ", ".join(pending)})] if pending else []


def plan_landing(project_root: Path, texts: Mapping, athlos: str) -> Landing:
    """What landing ``athlos`` does, without writing: the specifications and deltas it touches and what blocks it.

    The markers tagged with the athlos resolve in place; the delta ``<subject>.<athlos>.delta.spec.md`` beside a
    specification is merged into it, in number order, and deleted. A specification becomes ``landed`` only when no
    marker is left in it, and its summary table follows the tags (design section 6, 6.1).

    Raises:
        RecordError: the project's record does not parse.
        SpecError: the record's values are unusable, a delta has no specification, or there is nothing to land.
    """
    report = Report(texts, project_root)
    run = _open_run(project_root, texts, report)
    finished = functools.cache(functools.partial(_is_finished, project_root, texts))
    suffix = f".{athlos}{DELTA_SUFFIX}"
    deltas = {spec.path: spec for spec in run.specs if spec.path.endswith(suffix)}
    landings: list[tuple[Spec, Spec | None, _SpecLanding]] = []
    for spec in run.specs:
        if spec.path.endswith(DELTA_SUFFIX):
            continue
        delta = deltas.pop(spec.path.removesuffix(_SPEC_SUFFIX) + suffix, None)
        landing = _land_one(project_root, (spec, delta), athlos, texts, finished)
        if landing is not None:
            landings.append((spec, delta, landing))
    if deltas:
        [orphan, *_] = deltas
        specification = orphan.removesuffix(suffix) + _SPEC_SUFFIX
        raise SpecError(
            jsondata.fill(texts["errors"]["land_orphan"], {"delta": orphan, "specification": specification})
        )
    if not landings:
        raise SpecError(
            jsondata.fill(texts["errors"]["land_nothing"], {"athlos": athlos, "delta": f"<subject>{suffix}"})
        )
    return _landing_of(run, texts, athlos, landings)


_STEP_REQUIREMENT = re.compile(r"R(\d+)")
_Landings = Sequence[tuple[Spec, Spec | None, _SpecLanding]]


def _removed_numbers(landings: _Landings) -> dict[str, set[int]]:
    """``spec path -> numbers of the requirements this landing removes``, a delta's path included."""
    removed: dict[str, set[int]] = {}
    for spec, delta, landing in landings:
        for held in (spec, delta):
            if held is not None and landing.removed:
                removed.setdefault(held.path, set()).update(landing.removed)
    return removed


def _removed_step_indexes(run: _Run, steps: AthlosSteps, removed: Mapping[str, set[int]]) -> set[int]:
    """The positions of the steps of ``steps`` that resolve, unambiguously, to a scenario of a removed requirement."""
    tagging = [spec for spec in run.specs if steps.athlos in tagged_athloses(spec)]
    belonging = _belonging(run)
    gone: set[int] = set()
    for index, step in enumerate(steps.steps):
        if not step.scenario:
            continue  # free text names no scenario
        matches, ambiguous = _step_matches(step, steps.athlos, tagging, belonging)
        found = _STEP_REQUIREMENT.match(step.scenario)
        if len(matches) == 1 and not ambiguous and found and int(found.group(1)) in removed.get(matches[0].path, ()):
            gone.add(index)
    return gone


def _dropped_steps(run: _Run, landings: _Landings) -> list[tuple[AthlosSteps, set[int]]]:
    """The steps of the athlos files whose requirement this landing removes, by athlos file (R6.12).

    A step that names no scenario, or cannot be resolved to one, is not this landing's to judge.
    """
    removed = _removed_numbers(landings)
    if not removed or run.plans is None:
        return []
    found = [(steps, _removed_step_indexes(run, steps, removed)) for steps in run.plans.athloses]
    return [(steps, gone) for steps, gone in found if gone]


def _athlos_writes(
    dropped: Sequence[tuple[AthlosSteps, set[int]]], texts: Mapping
) -> tuple[list[tuple[Path, str]], list[str]]:
    """The athlos files without the dropped step lines, every other byte kept, and the lines that say so."""
    park_texts = park._texts()
    writes: list[tuple[Path, str]] = []
    lines: list[str] = []
    for steps, gone in dropped:
        original = steps.path.read_text(encoding="utf-8")
        writes.append((steps.path, park.athlos_text_without_steps(original, gone, steps.file, park_texts)))
        lines.extend(
            jsondata.fill(texts["land"]["step_dropped"], {"file": steps.file, "step": steps.steps[index].text})
            for index in sorted(gone)
        )
    return writes, lines


def _landing_of(run: _Run, texts: Mapping, athlos: str, landings: _Landings) -> Landing:
    project_root = run.root
    land = texts["land"]
    lines: list[str] = []
    follows: list[str] = []
    blockers = _step_blockers(project_root, texts, athlos)
    writes: list[tuple[Path, str]] = []
    deletes: list[Path] = []
    for spec, delta, landing in landings:
        original = (project_root / spec.path).read_text(encoding="utf-8")
        lines.extend(landing.lines)
        if delta is not None:
            lines.append(jsondata.fill(land["delta_deleted"], {"delta": delta.path, "spec": spec.path}))
            deletes.append(project_root / delta.path)
        design = _design_of(original, project_root / spec.path, project_root)
        follows.extend((*landing.follows, jsondata.fill(land["follow_design"], {"design": design})))
        blockers.extend(landing.blockers)
        writes.append((project_root / spec.path, landing.new_text))
    athlos_writes, dropped_lines = _athlos_writes(_dropped_steps(run, landings), texts)
    writes.extend(athlos_writes)
    lines.extend(dropped_lines)
    follows = list(dict.fromkeys(follows))
    lines.extend(follows)
    lines.append(land["follow_documents"])
    if blockers:
        lines.append(jsondata.fill(land["blocked"], {"athlos": athlos, "reasons": "; ".join(blockers)}))
    paths = [spec.path for spec, _, _ in landings] + [delta.path for _, delta, _ in landings if delta is not None]
    stems = [Path(spec.path).name.removesuffix(_SPEC_SUFFIX) for spec, _, _ in landings]
    return Landing(athlos, tuple(lines), tuple(writes), tuple(deletes), tuple(blockers), tuple(stems), tuple(paths))


def apply_landing(project_root: Path, texts: Mapping, athlos: str) -> None:
    """Write the landing of ``athlos``: the specifications and athlos files edited together, then the deltas deleted.

    The files go through ``park.write_files``, so a failure leaves every one as it was and the deltas stay. It
    commits nothing.

    Raises:
        RecordError: the project's record does not parse.
        SpecError: the athlos is not ready to land, or there is nothing to land.
    """
    landing = plan_landing(project_root, texts, athlos)
    if landing.blockers:
        raise SpecError(
            jsondata.fill(texts["errors"]["land_blocked"], {"athlos": athlos, "reasons": "; ".join(landing.blockers)})
        )
    park.write_files(landing.writes)
    for path in landing.deletes:
        path.unlink()


def commit_lines(landing: Landing, texts: Mapping) -> list[str]:
    """The commit to make after a landing, as two lines; the tool never makes it."""
    land = texts["land"]
    return [
        jsondata.fill(land["commit_add"], {"paths": " ".join(landing.paths)}),
        jsondata.fill(land["commit_message"], {"athlos": landing.athlos, "specs": ", ".join(landing.specs)}),
    ]


# --------------------------------------------------------------------------------------
# rename: a requirement's name rewritten everywhere a person wrote it (R15.6)
# --------------------------------------------------------------------------------------

_RENAME_TARGET = re.compile(r"^((?:[\w.-]+/)*[\w.-]+)#R(\d+)$")


@dataclass(frozen=True)
class _Edit:
    """One token to rewrite: the file, the line (from 1), the columns of the text replaced, and the new text."""

    path: Path
    line: int
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class Rename:
    """What ``rename`` prints and writes: the lines, each edited file with its new text, and the old names."""

    lines: tuple[str, ...]
    writes: tuple[tuple[Path, str], ...]
    old: str = ""


def _heading_edits(run: _Run, family: Sequence[Spec], number: int, name: str) -> list[_Edit]:
    """The token of every heading of ``R<number>`` in the specification and its delta files."""
    edits: list[_Edit] = []
    for spec in family:
        path = run.root / spec.path
        lines = path.read_text(encoding="utf-8").split("\n")
        for requirement in spec.requirements:
            head = REQUIREMENT_HEAD.match(lines[requirement.line - 1]) if requirement.number == number else None
            if head is not None:
                end = head.end(2) if head.group(2) is not None else head.end(1)
                edits.append(_Edit(path, requirement.line, head.start(1) - 1, end, f"R{number}-{name}"))
    return edits


def _citation_edits(run: _Run, subject: str, number: int, old: set[str], name: str) -> list[_Edit]:
    """The name of every citation of ``<subject>#R<number>`` that carries an old name, outside code and archives."""
    edits: list[_Edit] = []
    for path in citation_files(run.root) if old else ():
        for citation in citations(path, path.read_text(encoding="utf-8", errors="replace")):
            resolved = resolve_name(citation.name, old)
            if citation.subject == subject and citation.number == number and resolved:
                edits.append(_Edit(path, citation.line, citation.start, citation.start + len(resolved), name))
    return edits


def _step_edits(run: _Run, family: Sequence[Spec], number: int, old: set[str], name: str) -> list[_Edit]:
    """The name of every step of ``R<number>.<m>`` written with an old name, bare in an athlos the family tags."""
    subject = _subject(family[0])
    tagged = {athlos for spec in family for athlos in tagged_athloses(spec)}
    edits: list[_Edit] = []
    for steps in run.plans.athloses if run.plans and old else ():
        for step in steps.steps:
            resolved = resolve_name(step.name, old) if step.name and step.line else ""
            mine = step.spec.removesuffix(".spec") == subject if step.spec else steps.athlos in tagged
            if not resolved or not mine or _requirement_number(step.scenario) != number:
                continue
            line = steps.path.read_text(encoding="utf-8").split("\n")[step.line - 1]
            start = line.find(f"{step.scenario}-{resolved}") + len(step.scenario) + 1
            edits.append(_Edit(steps.path, step.line, start, start + len(resolved), name))
    return edits


def _rewritten(path: Path, edits: Sequence[_Edit]) -> str:
    """The text of ``path`` with ``edits`` made, right to left on each line so the columns hold."""
    lines = path.read_text(encoding="utf-8").split("\n")
    for edit in sorted(edits, key=lambda item: (item.line, item.start), reverse=True):
        text = lines[edit.line - 1]
        lines[edit.line - 1] = text[: edit.start] + edit.text + text[edit.end :]
    return "\n".join(lines)


def _rename_family(run: _Run, texts: Mapping, target: str, name: str) -> tuple[list[Spec], str, int]:
    """The specification and delta files ``target`` names, its subject and its number; refuses what cannot be."""
    errors = texts["errors"]
    match = _RENAME_TARGET.fullmatch(target)
    if match is None:
        raise SpecError(jsondata.fill(errors["rename_target"], {"target": target}))
    if not NAME_FORM.fullmatch(name):
        raise SpecError(jsondata.fill(errors["rename_form"], {"target": target, "name": name}))
    subject = Path(match.group(1)).name.removesuffix(".md").removesuffix(".spec")
    number = int(match.group(2))
    values = {"target": target, "subject": subject, "number": str(number), "name": name}
    family = [spec for spec in run.specs if _subject(spec) == subject]
    if not family:
        raise SpecError(jsondata.fill(errors["rename_spec"], values))
    held = [item for spec in family for item in spec.requirements]
    if not any(item.number == number for item in held):
        raise SpecError(jsondata.fill(errors["rename_number"], values))
    taken = next((item for item in held if item.number != number and item.name == name), None)
    if taken is not None:
        raise SpecError(jsondata.fill(errors["rename_taken"], {**values, "other": str(taken.number)}))
    return sorted(family, key=lambda spec: (bool(spec.delta), spec.path)), subject, number


def plan_rename(project_root: Path, texts: Mapping, target: str, name: str) -> Rename:
    """The rename of ``target`` (``<specification>#R<n>``) to ``name``, written nowhere yet (§4.3 rule 4).

    It rewrites the heading in the specification and its delta files, every citation outside code and archives,
    and every step that carries an old name.

    Raises:
        RecordError: the project's record does not parse.
        SpecError: the target or the name is unusable, or another requirement holds the name.
    """
    run = _open_run(project_root, texts, Report(texts, project_root))
    family, subject, number = _rename_family(run, texts, target, name)
    old = {item.name for spec in family for item in spec.requirements if item.number == number and _named(item)}
    edits = [
        *_heading_edits(run, family, number, name),
        *_citation_edits(run, subject, number, old, name),
        *_step_edits(run, family, number, old, name),
    ]
    by_path: dict[Path, list[_Edit]] = {}
    for edit in edits:
        by_path.setdefault(edit.path, []).append(edit)
    rename_texts = texts["rename"]
    lines = []
    for path, own in by_path.items():
        text = path.read_text(encoding="utf-8").split("\n")
        for edit in own:
            before = text[edit.line - 1][edit.start : edit.end]
            values = {"path": display_path(path, project_root), "line": str(edit.line), "before": before}
            lines.append(jsondata.fill(rename_texts["line"], {**values, "after": edit.text}))
    writes = tuple((path, _rewritten(path, own)) for path, own in by_path.items())
    return Rename(tuple(lines), writes, ", ".join(sorted(old)))


def rename_header(rename: Rename, texts: Mapping, target: str, name: str, *, applied: bool) -> str:
    """The first line ``rename`` prints: the target, its old name and its new one, preview or written."""
    shown = rename.old or texts["rename"]["unnamed"]
    key = "applied" if applied else "preview"
    return jsondata.fill(texts["rename"][key], {"target": target, "old": shown, "name": name})


def apply_rename(rename: Rename) -> None:
    """Write a planned rename through ``park.write_files``, so a failure leaves every file as it was."""
    park.write_files(rename.writes)


# --------------------------------------------------------------------------------------
# git: the base of the drift check and the pack of an athlos
# --------------------------------------------------------------------------------------

_GIT_SECONDS = 60
_BRANCH_ATHLOS = re.compile(r"^_aitna/((?:[A-Z]\d+|_T\d+))-.+\.(\d+)$")
_REMOTE = "origin"
_REMOTE_SECONDS = 10
_REMOTE_HEAD = re.compile(r"^ref: refs/heads/(\S+)\s+HEAD$", re.MULTILINE)
_LOCAL_TARGETS = ("develop", "main", "master")
_QUOTE_OF_SPEC = re.compile(r"^([\w./-]+\.spec)(?:\.md)? R(\d+): (.+)$", re.DOTALL)


def _git_run(root: Path, texts: Mapping, *args: str) -> subprocess.CompletedProcess[str]:
    """One git command in ``root``; its exit status is the caller's to read.

    Raises:
        SpecError: git is absent or does not answer in time.
    """
    try:
        return subprocess.run(  # a fixed argument list, no shell
            ["git", *args],
            cwd=root,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=_GIT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise SpecError(jsondata.fill(texts["errors"]["git"], {"args": " ".join(args), "why": str(exc)})) from exc


def _git(root: Path, texts: Mapping, *args: str) -> str:
    """The output of one git command in ``root``.

    Raises:
        SpecError: git fails, its own first line of complaint named.
    """
    done = _git_run(root, texts, *args)
    if done.returncode != 0:
        lines = done.stderr.strip().splitlines()
        why = lines[0] if lines else f"exit status {done.returncode}"
        raise SpecError(jsondata.fill(texts["errors"]["git"], {"args": " ".join(args), "why": why}))
    return done.stdout


def _text_at(root: Path, texts: Mapping, revision: str, path: str) -> str | None:
    """The text of ``path`` (from ``root``) at ``revision``, or ``None`` when the revision holds no such file."""
    done = _git_run(root, texts, "show", f"{revision}:./{path}")
    return done.stdout if done.returncode == 0 else None


def _remote_head(root: Path) -> str | None:
    """The branch the remote's HEAD names, or ``None`` when the remote does not answer or names none.

    It asks ``origin`` with no prompt and a short timeout; a missing remote, no network and a slow answer are the
    expected ways it does not answer, so none of them raises.
    """
    try:
        done = subprocess.run(  # a fixed argument list, no shell
            ["git", "ls-remote", "--symref", _REMOTE, "HEAD"],
            cwd=root,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            encoding="utf-8",
            errors="replace",
            timeout=_REMOTE_SECONDS,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    found = _REMOTE_HEAD.search(done.stdout) if done.returncode == 0 else None
    return found.group(1) if found else None


def _resolved(root: Path, texts: Mapping, name: str) -> str | None:
    """The ref of the branch ``name`` here, local or remote-tracking; ``None`` when neither is a commit."""
    for ref in (name, f"{_REMOTE}/{name}"):
        if _git_run(root, texts, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").returncode == 0:
            return ref
    return None


def _local_candidates(root: Path, texts: Mapping) -> list[str]:
    """Where a default branch is looked up with no remote answer: the local ``origin/HEAD``, then the usual names."""
    done = _git_run(root, texts, "symbolic-ref", "--quiet", "--short", f"refs/remotes/{_REMOTE}/HEAD")
    named = done.stdout.strip().removeprefix(f"{_REMOTE}/") if done.returncode == 0 else ""
    return [name for name in (named, *_LOCAL_TARGETS) if name]


def _target_ref(root: Path, texts: Mapping, target: str | None) -> str:
    """The target branch (D-A89-4-TARGET): the one named, else the remote's default branch.

    ``target`` is the ``--target`` option or the record's ``[git] default_branch``, the entry point's choice.
    With neither, ``git ls-remote --symref origin HEAD`` names the branch; when the remote does not answer, the
    first of the local ``origin/HEAD``, ``develop``, ``main`` and ``master`` that exists is taken.

    Raises:
        SpecError: no such branch is a commit of this repository.
    """
    if target:
        names = [target]
    else:
        remote = _remote_head(root)
        names = [remote] if remote else _local_candidates(root, texts)
    for name in names:
        ref = _resolved(root, texts, name)
        if ref is not None:
            return ref
    raise SpecError(jsondata.fill(texts["errors"]["no_target"], {"names": ", ".join(names)}))


def _short(root: Path, texts: Mapping, revision: str) -> str:
    return _git(root, texts, "rev-parse", "--short", revision).strip()


@dataclass(frozen=True)
class Base:
    """What a drift check compares against: the git revision and the athlos the checked-out branch belongs to.

    ``athlos`` is ``""`` when the branch name is no job branch's (``_aitna/<ergon>-<name>.<n>``).
    """

    ref: str
    athlos: str


def read_base(project_root: Path, texts: Mapping, ref: str, target: str | None = None) -> Base:
    """The base of ``spec check --base``: ``ref``, or the merge base with the target branch when ``ref`` is empty.

    Raises:
        SpecError: git cannot read the repository, ``ref`` is no commit, or no target branch exists.
    """
    if ref:
        _git(project_root, texts, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
        resolved = ref
    else:
        resolved = _git(project_root, texts, "merge-base", "HEAD", _target_ref(project_root, texts, target)).strip()
    branch = _git(project_root, texts, "rev-parse", "--abbrev-ref", "HEAD").strip()
    found = _BRANCH_ATHLOS.match(branch)
    return Base(resolved, f"{found.group(1)}.{found.group(2)}" if found else "")


def _find_definition(body: Sequence[ast.stmt], names: Sequence[str]) -> ast.AST | None:
    """The function or class at the dotted ``names`` chain below ``body``, or ``None``."""
    for node in body:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) and node.name == names[0]:
            return node if len(names) == 1 else _find_definition(node.body, names[1:])
    return None


def _unit_text(text: str | None, chain: str, suffix: str) -> str | None:
    """What a test is compared by (R12): a Python function's source, any other test by its file.

    ``None`` means the test is absent: no such file, or no such function in it. A Python file that does not
    parse is compared whole.
    """
    if text is None:
        return None
    if suffix != ".py" or not chain:
        return text
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return text
    names = chain.split("::")
    node = _find_definition(tree.body, names) or next(
        (
            item
            for item in ast.walk(tree)
            if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) and item.name == names[-1]
        ),
        None,
    )
    if node is None:
        return None
    first = min([node.lineno, *(decorator.lineno for decorator in node.decorator_list)])
    return "\n".join(text.split("\n")[first - 1 : node.end_lineno])


def _requirement_blocks(text: str) -> dict[int, str]:
    """``requirement number -> its block`` of a specification text, blank edges trimmed."""
    return {number: "\n".join(lines).strip() for number, lines in _segments(text) if number}


def _marks(run: _Run, athlos: str) -> set[tuple[str, int]]:
    """``(family, number)`` of every requirement the athlos marks ``MODIFIED`` or ``REMOVED`` right now."""
    return {
        (spec.family, requirement.number)
        for spec in run.specs
        for requirement in spec.requirements
        if athlos and requirement.marker.startswith(("MODIFIED", "REMOVED")) and _tagged_with(spec, requirement, athlos)
    }


def _landed_marks(run: _Run, base: Base, spec: Spec, before: str) -> set[int]:
    """The numbers of ``spec``'s requirements the athlos changed or removed and landed since the base.

    Landing drops a marker, so a requirement whose block differs from the base's while it is tagged with the
    athlos, or that has left the file, was changed under a marker that landing resolved.
    """
    now = (run.root / spec.path).read_text(encoding="utf-8", errors="replace")
    blocks, held = _requirement_blocks(before), _requirement_blocks(now)
    changed: set[int] = set()
    for number, block in blocks.items():
        current = next((item for item in spec.requirements if item.number == number), None)
        if number not in held or (
            held[number] != block and base.athlos and current is not None and _tagged_with(spec, current, base.athlos)
        ):
            changed.add(number)
    return changed


def _test_change(run: _Run, base: Base, key: tuple[str, str]) -> str:
    """``changed`` or ``deleted`` when the test at ``key`` differs from the base's, else ``""``."""
    texts, suffix = run.report.texts, Path(key[0]).suffix
    was = _unit_text(_text_at(run.root, texts, base.ref, key[0]), key[1], suffix)
    if was is None:
        return ""
    path = run.root / key[0]
    now = _unit_text(path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None, key[1], suffix)
    if was == now:
        return ""
    return "deleted" if now is None else "changed"


def _landed_requirement(old: Spec, scenario: Scenario) -> Requirement | None:
    """The requirement of ``scenario`` in the specification as the base had it, when it was landed there."""
    requirement = next((item for item in old.requirements if item.number == scenario.requirement), None)
    return None if requirement is None or requirement.malformed or requirement.marker else requirement


def _check_drift(run: _Run, base: Base) -> None:
    """A test that a landed requirement's scenario names changed or deleted since the base, with no marker (R12)."""
    marks = _marks(run, base.athlos)
    texts = run.report.texts
    reported: set[tuple[str, int, str]] = set()
    for spec in run.specs:
        before = None if _is_delta(spec) else _text_at(run.root, texts, base.ref, spec.path)
        if before is None:
            continue
        old = parse_spec(spec.path, before)
        excused = marks | {(spec.family, number) for number in _landed_marks(run, base, spec, before)}
        for scenario in old.scenarios:
            requirement = _landed_requirement(old, scenario)
            if requirement is None or (spec.family, requirement.number) in excused:
                continue
            for reference in scenario.references:
                key = _scenario_key(reference, run.root, run.config.test_root)
                seen = (spec.path, requirement.number, f"{key[0]}::{key[1]}" if key else "")
                change = _test_change(run, base, key) if key and seen not in reported else ""
                if not change or key is None:
                    continue
                reported.add(seen)
                current = next((item for item in spec.requirements if item.number == requirement.number), None)
                run.report.add(
                    "drift",
                    spec.path,
                    current.line if current else 0,
                    number=requirement.number,
                    test=f"{key[0]}::{key[1]}" if key[1] else key[0],
                    change=change,
                    ref=base.ref,
                    athlos=base.athlos or texts["drift_no_athlos"],
                    where=_where(spec),
                )


@dataclass(frozen=True)
class Pack:
    """What ``spec pack`` reads out for the review: the lines it prints and the findings that fail the carry."""

    athlos: str
    lines: tuple[str, ...]
    findings: tuple[findings.Finding, ...]


@dataclass(frozen=True)
class _Revisions:
    """The revisions a pack reads: the target, the merge base, the head and the last landing commit."""

    target: str
    base: str
    head: str
    landing: str  # ``""`` when the branch has no landing commit of the athlos
    reviewed: str  # the parent of the landing commit; the head when there is no landing commit


def _revisions(run: _Run, athlos: str, target: str | None) -> _Revisions:
    root, texts = run.root, run.report.texts
    target_ref = _target_ref(root, texts, target)
    base = _git(root, texts, "merge-base", "HEAD", target_ref).strip()
    log = _git(root, texts, "log", "--no-merges", "--format=%H%x09%s", f"{target_ref}..HEAD")
    pattern = re.compile(rf"^{re.escape(athlos)}: land\b")
    landing = next((line.partition("\t")[0] for line in log.splitlines() if pattern.match(line.partition("\t")[2])), "")
    reviewed = _git(root, texts, "rev-parse", f"{landing}^").strip() if landing else "HEAD"
    return _Revisions(target_ref, base, "HEAD", landing, reviewed)


def _waiting_athloses(spec: Spec, requirement: Requirement, athlos: str, finished: Callable[[str], bool]) -> list[str]:
    """The other athloses a requirement waits for: those its scenarios belong to that are not finished (R6.11)."""
    others = {
        other
        for scenario in spec.scenarios
        if scenario.requirement == requirement.number
        for other in scenario_athloses(spec, scenario)
    } - {athlos}
    return [other for other in sorted(others, key=_athlos_key) if not finished(other)]


def _check_unlanded(run: _Run, athlos: str, finished: Callable[[str], bool]) -> None:
    """The athlos still holds a marker of its own, or its delta file (R10.1)."""
    for spec in run.specs:
        if _is_delta(spec):
            if spec.delta == athlos:
                run.report.add("pack-delta-left", spec.path, athlos=athlos)
            continue
        for requirement in spec.requirements:
            own = requirement.marker and _tagged_with(spec, requirement, athlos)
            if own and not _waiting_athloses(spec, requirement, athlos, finished):
                run.report.add(
                    "pack-unlanded",
                    spec.path,
                    requirement.line,
                    number=requirement.number,
                    marker=requirement.marker,
                    athlos=athlos,
                    spec=spec.path,
                )


def _is_contract_path(run: _Run, path: str) -> bool:
    return path.endswith(_SPEC_SUFFIX) or any(spec.path == path for spec in run.specs)


def _named_tests(run: _Run, athlos: str, specs: Iterable[Spec]) -> set[str]:
    """The files the athlos's scenarios name as their tests, in ``specs``."""
    named: set[str] = set()
    for spec in specs:
        for scenario in spec.scenarios:
            if athlos not in scenario_athloses(spec, scenario):
                continue
            keys = (_scenario_key(reference, run.root, run.config.test_root) for reference in scenario.references)
            named.update(key[0] for key in keys if key is not None)
    return named


def _check_after_landing(run: _Run, athlos: str, revisions: _Revisions, reviewed_specs: Sequence[Spec]) -> None:
    """A commit after the last landing commit that touches the contract is fixed forward, never accepted (R10.2).

    A merge of the target branch does not count: its commits are the target's, and a merge commit is no change.
    """
    if not revisions.landing:
        return
    root, texts = run.root, run.report.texts
    contract_tests = _named_tests(run, athlos, [*run.specs, *reviewed_specs])
    listing = _git(root, texts, "rev-list", "--no-merges", f"{revisions.landing}..HEAD", f"^{revisions.target}")
    for commit in listing.split():
        names = _git(root, texts, "diff-tree", "-r", "--no-commit-id", "--name-only", "--relative", commit).splitlines()
        touched = [name for name in names if _is_contract_path(run, name) or name in contract_tests]
        if touched:
            run.report.add(
                "pack-contract-after",
                "",
                commit=_short(root, texts, commit),
                subject=_git(root, texts, "log", "-1", "--format=%s", commit).strip(),
                paths=", ".join(touched),
                landing=_short(root, texts, revisions.landing),
                athlos=athlos,
            )


def _changed_contract(run: _Run, revisions: _Revisions) -> list[str]:
    """The specification and delta files that differ between the merge base and the reviewed or the head text."""
    root, texts = run.root, run.report.texts
    names: set[str] = set()
    for end in {revisions.reviewed, revisions.head}:
        listing = _git(root, texts, "diff", "--name-only", "--no-renames", "--relative", revisions.base, end)
        names.update(name for name in listing.splitlines() if _is_contract_path(run, name))
    return sorted(names)


def _carried_lines(run: _Run, revisions: _Revisions, paths: Sequence[str]) -> list[str]:
    """The three texts of each changed specification: at the merge base, as reviewed, at the head (design 6.2)."""
    root, texts = run.root, run.report.texts
    pack_texts = texts["pack"]
    stops = [
        ("merge base", revisions.base, ""),
        ("as reviewed", revisions.reviewed, pack_texts["reviewed_of"]),
        ("head", revisions.head, ""),
    ]
    lines: list[str] = []
    for path in paths:
        for label, revision, note in stops:
            if label == "as reviewed" and not revisions.landing:
                continue
            shown = jsondata.fill(pack_texts["section"], {"path": path, "label": label, "note": note})
            text = _text_at(root, texts, revision, path)
            lines.extend([shown, *(text.rstrip("\n").split("\n") if text is not None else [pack_texts["absent"]])])
    return lines


def _check_target_moved(run: _Run, athlos: str, revisions: _Revisions) -> None:
    root, texts = run.root, run.report.texts
    done = _git_run(root, texts, "merge-base", "--is-ancestor", revisions.target, "HEAD")
    if done.returncode not in (0, 1):
        raise SpecError(
            jsondata.fill(texts["errors"]["git"], {"args": "merge-base --is-ancestor", "why": done.stderr.strip()})
        )
    if done.returncode == 1:
        run.report.add(
            "pack-target-stale",
            "",
            target=revisions.target,
            athlos=athlos,
        )


def _squashed(text: str) -> str:
    return " ".join(text.split())


def _quoted(requirement: Requirement, by_name: Mapping[str, str]) -> tuple[str, int, str]:
    """``(owner path, number, quote)`` a ``MODIFIED`` or ``REMOVED`` marker names; the owner is ``""`` for its own."""
    statement = requirement.marker[requirement.marker.index("(") + 1 : -1] if "(" in requirement.marker else ""
    found = _QUOTE_OF_SPEC.match(statement)
    if found is None:
        return "", requirement.number, statement
    name = f"{Path(found.group(1)).name}.md"
    return by_name.get(name, name), int(found.group(2)), found.group(3)


def _check_against_target(run: _Run, revisions: _Revisions, paths: Sequence[str]) -> None:
    """A quote the target moved, an ``ADDED`` number the target holds (R11.3), read from the text as reviewed."""
    root, texts = run.root, run.report.texts
    by_name = {Path(spec.path).name: spec.path for spec in run.specs}
    for path in paths:
        reviewed = _text_at(root, texts, revisions.reviewed, path)
        if reviewed is None:
            continue
        spec = parse_spec(path, reviewed)
        own = (Path(path).parent / spec.subject).as_posix() if spec.delta else path
        held = _requirement_blocks(_text_at(root, texts, revisions.target, own) or "")
        before = _requirement_blocks(_text_at(root, texts, revisions.base, path) or "")
        written = _requirement_blocks(reviewed)
        for requirement in spec.requirements:
            if before.get(requirement.number) == written.get(requirement.number):
                continue  # the branch did not write it: the merge base holds it as it stands
            kind = requirement.marker.split(" ", 1)[0]
            # a number the merge base and the target hold alike is the branch's to edit (naming it, R15.7): only one
            # the target holds otherwise is a clash
            clash = requirement.number in held and held[requirement.number] != before.get(requirement.number)
            if kind == "ADDED" and clash:
                free = max({*held, *(item.number for item in spec.requirements)}) + 1
                run.report.add(
                    "pack-number-held",
                    path,
                    requirement.line,
                    number=requirement.number,
                    spec=path,
                    target=revisions.target,
                    owner=own,
                    next=free,
                )
            elif kind in ("MODIFIED", "REMOVED"):
                _check_quote(run, requirement, (path, own, held), (revisions.target, by_name))


def _check_quote(
    run: _Run,
    requirement: Requirement,
    where: tuple[str, str, Mapping[int, str]],
    target: tuple[str, Mapping[str, str]],
) -> None:
    path, own, held = where
    owner, number, quote = _quoted(requirement, target[1])
    blocks = (
        held
        if not owner or owner == own
        else _requirement_blocks(_text_at(run.root, run.report.texts, target[0], owner) or "")
    )
    block = blocks.get(number)
    if block is not None and _squashed(quote) in _squashed(block):
        return
    run.report.add(
        "pack-quote-moved",
        path,
        requirement.line,
        number=number,
        spec=path,
        quote=quote,
        target=target[0],
        held=f"R{number} with a different text" if block is not None else f"no R{number}",
    )


def pack(project_root: Path, texts: Mapping, athlos: str, target: str | None = None) -> Pack:
    """What the review of a job branch reads before a carry or a pull request (D-A89-PACK (a), design 6.2).

    Fails the branch whose athlos still holds a marker or a delta file, whose target branch is not merged in,
    that has a commit touching the contract after its last landing commit, or whose quotes and added numbers
    the target has moved; carries each changed specification at the merge base, as reviewed (the parent of the
    landing commit, delta included) and at the head. It reads git and writes nothing.

    Raises:
        RecordError: the project's record does not parse.
        SpecError: the record's values are unusable, git cannot read the repository, or no target branch exists.
    """
    report = Report(texts, project_root)
    run = _open_run(project_root, texts, report)
    finished = functools.cache(functools.partial(_is_finished, project_root, texts))
    revisions = _revisions(run, athlos, target)
    paths = _changed_contract(run, revisions)
    reviewed_specs = [
        parse_spec(path, text)
        for path in paths
        if (text := _text_at(project_root, texts, revisions.reviewed, path)) is not None
    ]
    _check_unlanded(run, athlos, finished)
    _check_target_moved(run, athlos, revisions)
    _check_after_landing(run, athlos, revisions, reviewed_specs)
    _check_against_target(run, revisions, paths)
    landing = (
        _git(project_root, texts, "log", "-1", "--format=%s", revisions.landing).strip() if revisions.landing else ""
    )
    header = jsondata.fill(
        texts["pack"]["header"],
        {"athlos": athlos, "target": revisions.target, "landing": f'"{landing}"' if landing else texts["pack"]["none"]},
    )
    report.add("pack-summary", "", athlos=athlos, count=len(paths), target=revisions.target)
    return Pack(athlos, (header, *_carried_lines(run, revisions, paths)), tuple(report.findings))


# --------------------------------------------------------------------------------------
# the entry
# --------------------------------------------------------------------------------------


def _open_run(project_root: Path, texts: Mapping, report: Report) -> _Run:
    """Read the record, the specifications, the measurements and, when there are specifications, the plans.

    Raises:
        RecordError: the project's record does not parse.
        SpecError: the record's ``[spec]`` or ``[test]`` values are unusable.
    """
    config = read_config(project_root, texts)
    specs = tuple(
        parse_spec(report.display(path), path.read_text(encoding="utf-8", errors="replace"))
        for path in spec_files(project_root, config, texts)
    )
    measurements_path = aitna_root(project_root) / texts["measurements_file"]
    measurements = measurements_path.read_text(encoding="utf-8") if measurements_path.is_file() else ""
    plans = read_plans(project_root, report) if specs else None
    return _Run(project_root, config, specs, plans, measurements, report.display(measurements_path), report)


def check(project_root: Path, texts: Mapping, base: Base | None = None) -> list[findings.Finding]:
    """Every finding of the specification check of ``project_root``, in rule order, ending with a summary.

    With a ``base`` (``spec check --base``), a test that a landed requirement's scenario names and that changed
    since it, with no marker under the branch's athlos, is a finding too (R12).

    Raises:
        RecordError: the project's record does not parse.
        SpecError: the record's ``[spec]`` or ``[test]`` values are unusable, or git cannot read the base.
    """
    report = Report(texts, project_root)
    run = _open_run(project_root, texts, report)
    specs = run.specs
    if not specs:
        report.add("no-specs", "", paths=", ".join(run.config.paths))
        return report.findings
    checked = _check_plans(run)
    _check_names(run)
    _check_requirement_names(run)
    for spec in specs:
        _check_stage(run, spec)
        _check_requirements(run, spec)
        _check_scenarios(run, spec, checked)
        _check_table(run, spec)
        _check_open(run, spec)
        _check_modified(run, spec)
        _check_ground_stage(run, spec)
        if _is_delta(spec):
            _check_delta(run, spec)
    _check_citations(run)
    if base is not None:
        _check_drift(run, base)
    report.add(
        "summary",
        "",
        specs=len(specs),
        requirements=sum(len(spec.requirements) for spec in specs),
        scenarios=sum(len(spec.scenarios) for spec in specs),
    )
    return report.findings


def _run_check(args: argparse.Namespace, texts: Mapping) -> int:
    root, notice = resolve_project_root(args.root)
    if notice:
        raise SpecError(jsondata.fill(texts["errors"]["root"], {"notice": notice}))
    target = args.target or read_config(root, texts).default_branch
    base = None if args.base is None else read_base(root, texts, args.base, target)
    found = check(root, texts, base)
    findings.print_findings(found)
    return findings.exit_code(found, strict=args.strict)


def _run_pack(args: argparse.Namespace, texts: Mapping) -> int:
    """``pack <athlos>`` prints what the review reads, then its findings; 1 when one is an error."""
    root, notice = resolve_project_root(args.root)
    if notice:
        raise SpecError(jsondata.fill(texts["errors"]["root"], {"notice": notice}))
    packed = pack(root, texts, args.athlos, args.target or read_config(root, texts).default_branch)
    print("\n".join(packed.lines))
    findings.print_findings(packed.findings)
    return findings.exit_code(list(packed.findings))


def _run_show(args: argparse.Namespace, texts: Mapping) -> int:
    """``show <athlos>`` prints the steps' states; ``show --test`` the scenarios that name a test, 1 for none."""
    root, notice = resolve_project_root(args.root)
    if notice:
        raise SpecError(jsondata.fill(texts["errors"]["root"], {"notice": notice}))
    if args.test is None:
        states = show(root, texts, args.athlos)
        print("\n".join(show_lines(states, args.athlos, texts, show_heading(root, texts, args.athlos))))
        return 0
    lines = show_test(root, args.test, texts)
    if not lines:
        paths = ", ".join(read_config(root, texts).paths)
        print(jsondata.fill(texts["show"]["not_found"], {"test": args.test, "paths": paths}))
        return 1
    print("\n".join(lines))
    return 0


def _run_verify(args: argparse.Namespace, texts: Mapping) -> int:
    """``verify <athlos>`` runs the athlos's scenarios' unit tests and prints each step; 1 for a checked fail."""
    root, notice = resolve_project_root(args.root)
    if notice:
        raise SpecError(jsondata.fill(texts["errors"]["root"], {"notice": notice}))
    states = verify(root, texts, args.athlos)
    print("\n".join(verify_lines(states, args.athlos, texts, show_heading(root, texts, args.athlos))))
    bad = {texts["verify"]["state"]["fail"], texts["verify"]["state"]["missing"]}
    return 1 if any(item.checked and item.state in bad for item in states) else 0


def _run_land(args: argparse.Namespace, texts: Mapping) -> int:
    root, notice = resolve_project_root(args.root)
    if notice:
        raise SpecError(jsondata.fill(texts["errors"]["root"], {"notice": notice}))
    landing = plan_landing(root, texts, args.athlos)
    if args.apply:
        apply_landing(root, texts, args.athlos)
    header = texts["land"]["applied" if args.apply else "preview"]
    lines = [jsondata.fill(header, {"athlos": args.athlos}), *landing.lines]
    print("\n".join([*lines, *(commit_lines(landing, texts) if args.apply else [])]))
    return 0


def _run_rename(args: argparse.Namespace, texts: Mapping) -> int:
    root, notice = resolve_project_root(args.root)
    if notice:
        raise SpecError(jsondata.fill(texts["errors"]["root"], {"notice": notice}))
    rename = plan_rename(root, texts, args.requirement, args.name)
    if args.apply:
        apply_rename(rename)
    print("\n".join([rename_header(rename, texts, args.requirement, args.name, applied=args.apply), *rename.lines]))
    return 0


def _build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    common.add_argument(
        "--root",
        "--project-root",
        dest="root",
        type=Path,
        help="Project root. Defaults to the nearest parent holding AGENTS.md beside the dev layer.",
    )
    parser = argparse.ArgumentParser(description="Check a project's specifications.", allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    verb = commands.add_parser(
        "check", parents=[common], help="Check every specification the record names.", allow_abbrev=False
    )
    verb.add_argument("--strict", action="store_true", help="Warnings fail too.")
    verb.add_argument(
        "--base",
        nargs="?",
        const="",
        default=None,
        metavar="REF",
        help="Also fail a landed requirement's test changed since REF (default: the merge base with the target) "
        "with no marker under the branch's athlos.",
    )
    verb.add_argument(
        "--target",
        metavar="BRANCH",
        help="The target branch (default: [git] default_branch, else the remote's default branch).",
    )
    show_verb = commands.add_parser(
        "show",
        parents=[common],
        help="Show where each step of an athlos stands, or the scenario a test serves and its intent.",
        allow_abbrev=False,
    )
    subject = show_verb.add_mutually_exclusive_group(required=True)
    subject.add_argument("athlos", nargs="?", help="The athlos id, such as A89.2.")
    subject.add_argument(
        "--test", metavar="FILE::NAME", help="The test, written from the project root as in a reference."
    )
    verify_verb = commands.add_parser(
        "verify",
        parents=[common],
        help="Run the unit tests of an athlos's scenarios through the project's runner and report each step.",
        allow_abbrev=False,
    )
    verify_verb.add_argument("athlos", help="The athlos id, such as A89.6.")
    land_verb = commands.add_parser(
        "land",
        parents=[common],
        help="Preview, or with --apply write, the landing of an athlos's requirements.",
        allow_abbrev=False,
    )
    land_verb.add_argument("athlos", help="The athlos id, such as A89.2.")
    land_verb.add_argument("--apply", action="store_true", help="Write the landing; it commits nothing.")
    pack_verb = commands.add_parser(
        "pack",
        parents=[common],
        help="Read what the review of an athlos's job branch needs, and fail what is not ready to carry.",
        allow_abbrev=False,
    )
    pack_verb.add_argument("athlos", help="The athlos id, such as A89.4.")
    pack_verb.add_argument(
        "--target",
        metavar="BRANCH",
        help="The target branch (default: [git] default_branch, else the remote's default branch).",
    )
    rename_verb = commands.add_parser(
        "rename",
        parents=[common],
        help="Preview, or with --apply write, a requirement's new name at its heading, its citations and its steps.",
        allow_abbrev=False,
    )
    rename_verb.add_argument("requirement", help="The requirement, as <specification>#R<n>, such as spec-notation#R14.")
    rename_verb.add_argument("name", help="The new name: 2 to 4 lowercase words joined by -, such as keeps-ground.")
    rename_verb.add_argument("--apply", action="store_true", help="Write the rename; it commits nothing.")
    return parser


_COMMANDS: Mapping[str, Callable[[argparse.Namespace, Mapping], int]] = {
    "check": _run_check,
    "show": _run_show,
    "verify": _run_verify,
    "land": _run_land,
    "pack": _run_pack,
    "rename": _run_rename,
}


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point: ``check`` exits by the findings contract, ``show --test`` 1 when no scenario names the test.

    A failure to run exits 2.
    """
    args = _build_parser().parse_args(argv)
    texts = spec_texts()
    try:
        return _COMMANDS[args.command](args, texts)
    except (SpecError, RecordError, jsondata.DataFileError, ValueError) as exc:
        message = str(exc)
        print(message if message.startswith("error:") else jsondata.fill(texts["errors"]["record"], {"exc": message}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
