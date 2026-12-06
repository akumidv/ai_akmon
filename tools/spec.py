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
- an ``ADDED`` requirement of a specification, not of a delta, names no ground (``[spec] require_ground``).

``show --test <file>::<name>`` prints every scenario that names the test, with its requirement, the ground,
the athloses and the design; none found exits 1.

Where no ergon root exists the rules that read plans are skipped and one line names them. Every finding
is a ``common.findings`` envelope whose ``fix`` says what makes it pass; all texts live in ``spec.json`` so
the JavaScript twin shares them. Stdlib-only; only ``land --apply`` writes, and it never runs git.

    python3 tools/spec.py check [--root DIR] [--strict]
    python3 tools/spec.py show <athlos> [--root DIR]
    python3 tools/spec.py show --test <file>::<name> [--root DIR]
    python3 tools/spec.py land <athlos> [--apply] [--root DIR]

``show`` prints where each step of an athlos stands, derived and never stored: ``done`` (checked, its test
exists), ``failing`` (checked, its test is missing) or ``open`` (not checked); it does not run the tests.
``land`` previews the resolution of the markers tagged with an athlos, merges and deletes the athlos's delta
file, and with ``--apply`` writes it and prints the commit to make; it commits nothing. A requirement several
athloses share keeps its marker until the last of them lands, and the steps of a removed requirement leave
the athlos files with it, written through ``park``'s writer in the same set as the specifications.
"""

from __future__ import annotations

import argparse
import functools
import os
import posixpath
import re
import sys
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
    DELTA_SUFFIX,
    DESIGN_LINK,
    MARKER,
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
    marker_ground,
    marker_is_valid,
    parse_athlos_groups,  # noqa: F401 — re-exported: callers read it here
    parse_requirement,
    parse_spec,
    read_config,
    scenario_athloses,
    scenario_id,
    spec_files,
    spec_texts,
    split_top_level,
    tagged_athloses,
    unaccepted_specs,  # noqa: F401 — re-exported: callers read it here
)

from common import findings, jsondata
from common.project_root import aitna_root, ergon_root, resolve_project_root
from common.record import RecordError

_MEASUREMENT_ID = re.compile(r"^M\d+$")
_STEP = re.compile(r"^(?:([\w.-]+)#)?(R\d+(?:\.\d+)?)(?!\w)")
_OTHER_SPEC = re.compile(r"([\w./-]+\.spec)(?:\.md)?(?:#|\s+)R(\d+)")
_PLACEHOLDER_ID = "M<n>"
_NO_HINT = "<the path from the project root>"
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
    """One step of an athlos file: its line, its state and, for an ``R`` step, the id it names."""

    line: int
    text: str
    checked: bool
    spec: str
    scenario: str


@dataclass(frozen=True)
class AthlosSteps:
    """The steps of one athlos, read from its ``ATHLOS.md``."""

    athlos: str
    file: str
    steps: tuple[Step, ...]
    path: Path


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
    return Step(line, text, checked, match.group(1) or "", match.group(2))


def _athlos_steps(athlos: str, path: Path, doc: park.AthlosDoc, report: Report) -> AthlosSteps:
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
    return AthlosSteps(athlos, report.display(path), steps, path)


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
    return None if doc is None else _athlos_steps(line.id, path, doc, report)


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
        if requirement.athlos_error:
            run.report.add(
                "athlos-tag", spec.path, requirement.line, number=requirement.number, text=requirement.athlos_text
            )
        if requirement.number not in with_scenario:
            run.report.add("requirement-no-scenario", spec.path, requirement.line, number=requirement.number)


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
    match = ATHLOS_PARTS.match(athlos)
    return (match.group(1), 0, int(match.group(2))) if match else (athlos, 0, 0)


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


def _added_numbers(spec: Spec) -> set[int]:
    return {requirement.number for requirement in spec.requirements if requirement.marker.startswith("ADDED")}


def _check_delta(run: _Run, spec: Spec) -> None:
    """The rules of a delta file (R8): its specification beside it and landed, its numbers, its own stage."""
    if not spec.delta:
        run.report.add("delta-name", spec.path, name=Path(spec.path).name)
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
# show: where each step of an athlos stands
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class StepState:
    """One step of an athlos as ``show`` prints it: its label, its derived state and, when failing, why."""

    step: str
    state: str
    reason: str = ""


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
    label = f"{step.spec}#{step.scenario}" if step.spec else step.scenario
    matches, ambiguous = _step_matches(step, steps.athlos, tagging, belonging)
    if ambiguous:
        choices = _choices(step, tagging)
        reason = jsondata.fill(reasons["ambiguous"], {"athlos": steps.athlos, "choices": choices})
        return StepState(label, states["failing"], reason)
    if len(matches) != 1:
        return StepState(label, states["failing"], jsondata.fill(reasons["no_scenario"], {"athlos": steps.athlos}))
    if not step.checked:
        return StepState(label, states["open"])
    spec = matches[0]
    if spec.stage not in ("accepted", "landed"):
        reason = jsondata.fill(reasons["unaccepted"], {"spec": spec.path, "stage": spec.stage or "without a stage"})
        return StepState(label, states["failing"], reason)
    problem = _scenario_problem(run, spec, belonging[(spec.path, steps.athlos)][step.scenario])
    return StepState(label, states["failing"], problem) if problem else StepState(label, states["done"])


def show(project_root: Path, texts: Mapping, athlos: str) -> list[StepState]:
    """The state of every step of ``athlos``, in the order of its ``ATHLOS.md``.

    A step is ``done`` when it is checked and its scenario's test exists, ``failing`` when it is checked and the
    test is missing, or it names no scenario, and ``open`` when it is not checked. The tests are not run: the
    project's runner owns that (design §5.2).

    Raises:
        RecordError: the project's record does not parse.
        SpecError: the record's values are unusable, or no open athlos has these steps.
    """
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
    tagging = [spec for spec in run.specs if athlos in tagged_athloses(spec)]
    belonging = _belonging(run)
    return [_step_state(run, found[0], step, tagging, belonging) for step in found[0].steps]


def show_lines(states: Sequence[StepState], athlos: str, texts: Mapping) -> list[str]:
    """The lines ``show`` prints: one per step, then one summary."""
    show_texts = texts["show"]
    lines = [
        jsondata.fill(
            show_texts["line_reason" if item.reason else "line"],
            {"step": item.step, "state": item.state, "reason": item.reason},
        )
        for item in states
    ]
    counts = {name: sum(item.state == label for item in states) for name, label in show_texts["state"].items()}
    lines.append(jsondata.fill(show_texts["summary"], {"athlos": athlos, **counts}))
    return lines


# --------------------------------------------------------------------------------------
# the way back from a test
# --------------------------------------------------------------------------------------


_SHOWN_KINDS = ("unit", "twin", "conf")
_PARAMETER_ID = re.compile(r"\[[^\]]*\]$")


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
        ("requirement", {"number": scenario.requirement, "title": requirement.title if requirement else none}),
        ("ground", {"ground": (marker_ground(requirement.marker) if requirement else "") or none}),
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
    """The lines of a requirement block with its heading cut to ``### R<n> — <title> · <athloses>``."""
    head = REQUIREMENT_HEAD.match(lines[0])
    body = REQUIREMENT_BODY.match(head.group(2)) if head else None
    if head is None or body is None:
        return list(lines)
    requirement = parse_requirement(int(head.group(1)), 0, lines[0], head.group(2))
    if not requirement.marker:
        return list(lines)
    athloses = f" · {requirement.athlos_text}" if requirement.athlos_text else ""
    return [f"### R{requirement.number} — {split_top_level(body.group(1))[0]}{athloses}", *lines[1:]]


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
        others = {
            athlos
            for scenario in self.spec.scenarios
            if scenario.requirement == requirement.number
            for athlos in scenario_athloses(self.spec, scenario)
        } - {self.athlos}
        return [athlos for athlos in sorted(others, key=_athlos_key) if not self.finished(athlos)]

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


def check(project_root: Path, texts: Mapping) -> list[findings.Finding]:
    """Every finding of the specification check of ``project_root``, in rule order, ending with a summary.

    Raises:
        RecordError: the project's record does not parse.
        SpecError: the record's ``[spec]`` or ``[test]`` values are unusable.
    """
    report = Report(texts, project_root)
    run = _open_run(project_root, texts, report)
    specs = run.specs
    if not specs:
        report.add("no-specs", "", paths=", ".join(run.config.paths))
        return report.findings
    checked = _check_plans(run)
    _check_names(run)
    for spec in specs:
        _check_stage(run, spec)
        _check_requirements(run, spec)
        _check_scenarios(run, spec, checked)
        _check_table(run, spec)
        _check_open(run, spec)
        _check_modified(run, spec)
        if _is_delta(spec):
            _check_delta(run, spec)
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
    found = check(root, texts)
    findings.print_findings(found)
    return findings.exit_code(found, strict=args.strict)


def _run_show(args: argparse.Namespace, texts: Mapping) -> int:
    """``show <athlos>`` prints the steps' states; ``show --test`` the scenarios that name a test, 1 for none."""
    root, notice = resolve_project_root(args.root)
    if notice:
        raise SpecError(jsondata.fill(texts["errors"]["root"], {"notice": notice}))
    if args.test is None:
        print("\n".join(show_lines(show(root, texts, args.athlos), args.athlos, texts)))
        return 0
    lines = show_test(root, args.test, texts)
    if not lines:
        paths = ", ".join(read_config(root, texts).paths)
        print(jsondata.fill(texts["show"]["not_found"], {"test": args.test, "paths": paths}))
        return 1
    print("\n".join(lines))
    return 0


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
    land_verb = commands.add_parser(
        "land",
        parents=[common],
        help="Preview, or with --apply write, the landing of an athlos's requirements.",
        allow_abbrev=False,
    )
    land_verb.add_argument("athlos", help="The athlos id, such as A89.2.")
    land_verb.add_argument("--apply", action="store_true", help="Write the landing; it commits nothing.")
    return parser


_COMMANDS: Mapping[str, Callable[[argparse.Namespace, Mapping], int]] = {
    "check": _run_check,
    "show": _run_show,
    "land": _run_land,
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
