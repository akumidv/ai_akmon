#!/usr/bin/env python3
"""The specification check: ``akmon tool spec check``.

Reads every specification the project's record names (``[spec] paths``, default
``docs/design/**/*.spec.md``) and the ergon plans under ``<dev root>/.ergon/``, and fails on every rule
of the notation (``docs/design/work-orchestration/spec-notation.md`` §4 to §7, specification R1 to R5):

- a requirement with no scenario, a scenario with no test reference;
- a checked step whose test does not exist (a ``live M<n>`` whose measurement row is missing included);
- an athlos's ``R`` steps and the scenarios that belong to it by their tags differ, or the summary table
  disagrees with the tags, or a specification names an athlos no plan declares;
- a step is checked in a specification that is not ``accepted`` or ``landed``; a ``landed`` one keeps a
  marker or a scenario without an existing test; a marker does not parse;
- an ``accepted`` or ``landed`` specification keeps an ``[OPEN D-…]`` marker;
- a test reference is an absolute path, or a bare file name where the record names no ``[test] root``.

Where no ergon root exists the rules that read plans are skipped and one line names them. Every finding
is a ``common.findings`` envelope whose ``fix`` says what makes it pass; all texts live in ``spec.json`` so
the JavaScript twin shares them. Stdlib-only; it reads, never writes, and never runs git.

    python3 tools/spec.py check [--root DIR] [--strict]
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

# The tree root, so the shared ``common`` package resolves from the mounted tree and from a materialized
# copy alike, and the park folder, whose plan and athlos readers this check reuses (the way
# ``tasks/archive.py`` reaches ``common``).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent / "park"))

import park

from common import findings, jsondata
from common.project_root import aitna_root, ergon_root, resolve_project_root
from common.record import RecordError, read_akmon_toml_strict

_RECORD_FILE = ".akmon.toml"
_ATHLOS_ID = r"(?:[A-Z]\d+|_T\d+)\.\d+"
_REQUIREMENT_HEAD = re.compile(r"^###\s+R(\d+)\b(.*)$")
_REQUIREMENT_BODY = re.compile(r"^ — (.+)$")
_SCENARIO_HEAD = re.compile(r"^- \*\*R(\d+)\.(\d+)\b")
_STAGE_LINE = re.compile(r"^>\s*\*\*Stage:\s*([^.*]*?)\s*\.?\*\*")
_TABLE_HEADER = re.compile(r"^\|\s*Athlos\s*\|")
_TABLE_ROW = re.compile(rf"^\|\s*({_ATHLOS_ID})\b[^|]*\|([^|]*)\|")
_REQUIREMENT_RANGE = re.compile(r"R(\d+)(?:\.\d+)?(?:\s*[\u2013-]\s*R(\d+)(?:\.\d+)?)?")
_OPEN_MARKER = re.compile(r"\[OPEN\s+(D-[A-Za-z0-9][\w-]*)")
_CODE_SPAN = re.compile(r"`[^`]*`")
_ATHLOS_PIECE = re.compile(rf"({_ATHLOS_ID})(?:\s*[\u2013-]\s*({_ATHLOS_ID}))?")
_ATHLOS_SPLIT = re.compile(r"\s*,\s*|\s+and\s+")
_ATHLOS_PARTS = re.compile(r"^((?:[A-Z]\d+|_T\d+))\.(\d+)$")
_MARKER = re.compile(r"^(ADDED|MODIFIED|REMOVED)(?: \((.+)\))?$", re.DOTALL)
_TEST_TAIL = re.compile(r"\bTests?:\s*(.*)$")
_TAIL_TAG = re.compile(r"\s·\s+([^·`]+)$")
_BACKTICKED = re.compile(r"`([^`]+)`")
_REFERENCE = re.compile(r"^(unit|twin|conf|live)(?:\s+(.*))?$")
_MEASUREMENT_ID = re.compile(r"^M\d+$")
_STEP = re.compile(r"^(?:([\w.-]+)#)?(R\d+(?:\.\d+)?)(?!\w)")
_OTHER_SPEC = re.compile(r"([\w./-]+\.spec)(?:\.md)?(?:#|\s+)R(\d+)")
_PLACEHOLDER_ID = "M<n>"
_RANGE_RUN = 3  # a run of this many consecutive requirements is written as a range


class SpecError(Exception):
    """The check cannot run: the record, the root or the paths are unusable. The message is one line."""


class SpecReferenceError(Exception):
    """A test reference's path breaks the project-root rule; ``rule`` names the finding, ``values`` fill it."""

    def __init__(self, rule: str, values: Mapping[str, str]) -> None:
        super().__init__(rule)
        self.rule = rule
        self.values = values


def _texts() -> dict:
    """The tool's texts (``spec.json``), read on the call that needs them."""
    return jsondata.read(Path(__file__).parent / "spec.json")


# --------------------------------------------------------------------------------------
# the data a specification parses into
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Reference:
    """One test reference of a scenario: its kind, the text after the kind, and the item as written."""

    kind: str
    target: str
    raw: str


@dataclass(frozen=True)
class Requirement:
    """A ``### R<n>`` line: its marker as written (``""`` when absent) and its athloses as groups.

    A group is one list element of the athlos part; a range expands to its group's every athlos.
    ``malformed`` marks a line that does not read ``### R<n> — <title> ...``; ``athlos_error`` an
    athlos part that does not parse.
    """

    number: int
    line: int
    text: str
    marker: str = ""
    athlos_text: str = ""
    groups: tuple[tuple[str, ...], ...] = ()
    malformed: bool = False
    athlos_error: bool = False


@dataclass(frozen=True)
class Scenario:
    """A ``- **R<n>.<m> — …**`` list item, wrapped lines joined; ``tag`` is its own trailing athlos tag."""

    requirement: int
    number: int
    line: int
    references: tuple[Reference, ...] = ()
    tag: tuple[str, ...] = ()


@dataclass(frozen=True)
class TableRow:
    """A row of the ``| Athlos | Requirements |`` table: its athlos and the requirement numbers it lists."""

    line: int
    athlos: str
    requirements: frozenset[int]


@dataclass(frozen=True)
class Spec:
    """One specification file as parsed: stage, requirements, scenarios, table and open markers."""

    path: str
    stem: str
    stage: str
    stage_line: int
    requirements: tuple[Requirement, ...]
    scenarios: tuple[Scenario, ...]
    table: tuple[TableRow, ...]
    table_line: int
    opens: tuple[tuple[int, str], ...]


@dataclass(frozen=True)
class SpecConfig:
    """What the record says the check needs: the specification globs and the ``[test] root``."""

    paths: tuple[str, ...]
    test_root: str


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
        try:
            return path.relative_to(self.root).as_posix()
        except ValueError:
            return str(path)


# --------------------------------------------------------------------------------------
# parsing a specification
# --------------------------------------------------------------------------------------


def _visible_lines(text: str) -> list[tuple[int, str]]:
    """``(line number, line)`` pairs outside fenced code blocks."""
    visible: list[tuple[int, str]] = []
    fenced = False
    for number, line in enumerate(text.split("\n"), start=1):
        if line.strip().startswith("```"):
            fenced = not fenced
        elif not fenced:
            visible.append((number, line))
    return visible


def _expand_athlos_range(start: str, end: str | None) -> tuple[str, ...]:
    if end is None:
        return (start,)
    first, last = _ATHLOS_PARTS.match(start), _ATHLOS_PARTS.match(end)
    if first is None or last is None or first.group(1) != last.group(1) or int(last.group(2)) < int(first.group(2)):
        raise ValueError(f"{start}\u2013{end} is not a range")
    return tuple(f"{first.group(1)}.{number}" for number in range(int(first.group(2)), int(last.group(2)) + 1))


def parse_athlos_groups(text: str) -> tuple[tuple[str, ...], ...]:
    """The athloses a requirement line or a scenario tag names, one group per list element.

    Raises:
        ValueError: a piece is neither an athlos id nor a range of them.
    """
    groups = []
    for piece in _ATHLOS_SPLIT.split(text.strip()):
        match = _ATHLOS_PIECE.fullmatch(piece)
        if match is None:
            raise ValueError(f"{piece!r} is not an athlos id or a range")
        groups.append(_expand_athlos_range(match.group(1), match.group(2)))
    return tuple(groups)


def _balanced(text: str) -> bool:
    depth = 0
    for char in text:
        depth += (char == "(") - (char == ")")
        if depth < 0:
            return False
    return depth == 0


def _split_top_level(text: str, separator: str = " · ") -> list[str]:
    """``text`` split at ``separator`` outside parentheses and backticks, so a marker may hold its own dots."""
    parts: list[str] = []
    depth = 0
    quoted = False
    start = 0
    index = 0
    while index < len(text):
        char = text[index]
        if char == "`":
            quoted = not quoted
        elif not quoted:
            depth += (char == "(") - (char == ")")
            if depth == 0 and text.startswith(separator, index):
                parts.append(text[start:index].strip())
                index += len(separator)
                start = index
                continue
        index += 1
    parts.append(text[start:].strip())
    return parts


def marker_is_valid(marker: str) -> bool:
    """Whether ``marker`` is ``ADDED``, ``ADDED (<ground>)``, ``MODIFIED (<statement>)`` or ``REMOVED (...)``."""
    match = _MARKER.match(marker)
    if match is None:
        return False
    if match.group(1) != "ADDED" and match.group(2) is None:
        return False
    return match.group(2) is None or _balanced(match.group(2))


def _athlos_groups_or_none(text: str) -> tuple[tuple[str, ...], ...] | None:
    try:
        return parse_athlos_groups(text)
    except ValueError:
        return None


def _parse_requirement(number: int, line: int, text: str, rest: str) -> Requirement:
    body = _REQUIREMENT_BODY.match(rest)
    if body is None:
        return Requirement(number, line, text, malformed=True)
    parts = _split_top_level(body.group(1))
    marker, athlos_text = "", ""
    if len(parts) == 2 and _athlos_groups_or_none(parts[1]) is not None:  # noqa: PLR2004 — title, athloses: a landed line
        athlos_text = parts[1]
    elif len(parts) >= 2:  # noqa: PLR2004
        marker = parts[1]
        athlos_text = " · ".join(parts[2:])
    groups = _athlos_groups_or_none(athlos_text) if athlos_text else ()
    return Requirement(
        number, line, text, marker, athlos_text, groups or (), athlos_error=bool(athlos_text) and groups is None
    )


def _scenario_text(lines: Sequence[tuple[int, str]], index: int) -> str:
    """The scenario at ``lines[index]`` with its indented continuation lines joined by spaces."""
    number, first = lines[index]
    pieces = [first.strip()]
    for next_number, next_line in lines[index + 1 :]:
        if next_number != number + 1 or not next_line.strip() or not next_line[0].isspace():
            break
        pieces.append(next_line.strip())
        number = next_number
    return " ".join(pieces)


def _parse_references(text: str) -> tuple[Reference, ...]:
    tail = _TEST_TAIL.search(text)
    if tail is None:
        return ()
    found = []
    for item in _BACKTICKED.findall(tail.group(1)):
        match = _REFERENCE.match(item.strip())
        if match is not None:
            found.append(Reference(match.group(1), (match.group(2) or "").strip(), item.strip()))
    return tuple(found)


def _parse_scenario(match: re.Match[str], line: int, text: str) -> Scenario:
    tag_match = _TAIL_TAG.search(text)
    groups = _athlos_groups_or_none(tag_match.group(1)) if tag_match else None
    tag = tuple(athlos for group in groups for athlos in group) if groups else ()
    body = text[: tag_match.start()] if tag and tag_match else text
    return Scenario(int(match.group(1)), int(match.group(2)), line, _parse_references(body), tag)


def _requirement_numbers(cell: str) -> frozenset[int]:
    numbers: set[int] = set()
    for match in _REQUIREMENT_RANGE.finditer(cell):
        first = int(match.group(1))
        numbers.update(range(first, int(match.group(2) or first) + 1))
    return frozenset(numbers)


def parse_spec(path: str, text: str) -> Spec:
    """A specification file as its stage, requirements, scenarios, table and open markers."""
    lines = _visible_lines(text)
    stage, stage_line, table_line = "", 0, 0
    requirements: list[Requirement] = []
    scenarios: list[Scenario] = []
    table: list[TableRow] = []
    opens: list[tuple[int, str]] = []
    for index, (number, line) in enumerate(lines):
        head, scenario = _REQUIREMENT_HEAD.match(line), _SCENARIO_HEAD.match(line)
        if head:
            requirements.append(_parse_requirement(int(head.group(1)), number, line, head.group(2)))
        elif scenario:
            scenarios.append(_parse_scenario(scenario, number, _scenario_text(lines, index)))
        elif not stage and not requirements and (found := _STAGE_LINE.match(line)):
            stage, stage_line = found.group(1), number
        elif _TABLE_HEADER.match(line):
            table_line = number
        elif row := _TABLE_ROW.match(line):
            table.append(TableRow(number, row.group(1), _requirement_numbers(row.group(2))))
        opens.extend((number, code) for code in _OPEN_MARKER.findall(_CODE_SPAN.sub("", line)))
    stem = Path(path).name.removesuffix(".md")
    return Spec(
        path, stem, stage, stage_line, tuple(requirements), tuple(scenarios), tuple(table), table_line, tuple(opens)
    )


def scenario_id(scenario: Scenario) -> str:
    """``R<n>.<m>``, the scenario's id."""
    return f"R{scenario.requirement}.{scenario.number}"


def scenario_athloses(spec: Spec, scenario: Scenario) -> tuple[str, ...]:
    """The athloses a scenario belongs to: its own tag, else its requirement's first group (D-A89-STEPS)."""
    if scenario.tag:
        return scenario.tag
    for requirement in spec.requirements:
        if requirement.number == scenario.requirement:
            return requirement.groups[0] if requirement.groups else ()
    return ()


def tagged_athloses(spec: Spec) -> dict[str, int]:
    """Every athlos the specification names, with the first line that names it."""
    named: dict[str, int] = {}
    for requirement in spec.requirements:
        for group in requirement.groups:
            for athlos in group:
                named.setdefault(athlos, requirement.line)
    for scenario in spec.scenarios:
        for athlos in scenario.tag:
            named.setdefault(athlos, scenario.line)
    return named


# --------------------------------------------------------------------------------------
# the record, the files and the plans
# --------------------------------------------------------------------------------------


def read_config(project_root: Path, texts: Mapping) -> SpecConfig:
    """``[spec] paths`` and ``[test] root`` of the record, read strictly.

    Raises:
        RecordError: the record does not parse.
        SpecError: a value has the wrong type.
    """
    record = read_akmon_toml_strict(aitna_root(project_root) / _RECORD_FILE)
    spec_table = record.get("spec", {})
    paths = spec_table.get("paths", texts["default_paths"]) if isinstance(spec_table, dict) else None
    if not isinstance(paths, list) or not all(isinstance(path, str) for path in paths):
        raise SpecError(jsondata.fill(texts["errors"]["paths"], {"value": repr(paths)}))
    test_table = record.get("test", {})
    test_root = test_table.get("root", "") if isinstance(test_table, dict) else ""
    if not isinstance(test_root, str):
        raise SpecError(jsondata.fill(texts["errors"]["test_root"], {"value": repr(test_root)}))
    return SpecConfig(tuple(paths), test_root.strip("/"))


def _unusable_glob(pattern: str) -> str:
    """The key of ``glob_why`` naming what is wrong with a ``[spec] paths`` glob, or ``""`` when it is usable."""
    parts = [part for part in pattern.split("/") if part not in ("", ".")]
    if pattern.startswith("/"):
        return "absolute"
    if not parts:
        return "empty"
    return "parent" if ".." in parts else ""


def spec_files(project_root: Path, config: SpecConfig, texts: Mapping) -> list[Path]:
    """The specification files the record's globs match from the project root, sorted, each once.

    A glob that is empty, absolute or climbs out with ``..`` is refused here, so the refusal does not depend
    on the interpreter's own ``glob`` (its sentence differs between versions) and the twin says the same.

    Raises:
        SpecError: a glob is unusable.
    """
    found: set[Path] = set()
    for pattern in config.paths:
        why = _unusable_glob(pattern)
        if why:
            raise SpecError(
                jsondata.fill(
                    texts["errors"]["glob"], {"pattern": repr(pattern), "why": texts["errors"]["glob_why"][why]}
                )
            )
        found.update(path for path in project_root.glob(pattern) if path.is_file())
    return sorted(found)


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
    return AthlosSteps(athlos, report.display(path), steps)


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
    return "<the path from the project root>"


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


def _check_stage(run: _Run, spec: Spec) -> None:
    if not spec.stage_line:
        run.report.add("stage-missing", spec.path)
    elif spec.stage not in run.report.texts["stages"]:
        run.report.add("stage-invalid", spec.path, spec.stage_line, stage=spec.stage)


def _check_marker(run: _Run, spec: Spec, requirement: Requirement) -> None:
    if requirement.marker and not marker_is_valid(requirement.marker):
        run.report.add("marker", spec.path, requirement.line, number=requirement.number, marker=requirement.marker)
    elif requirement.marker and spec.stage == "landed":
        run.report.add(
            "landed-marker", spec.path, requirement.line, number=requirement.number, marker=requirement.marker
        )
    elif not requirement.marker and spec.stage != "landed":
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
    match = _ATHLOS_PARTS.match(athlos)
    return (match.group(1), 0, int(match.group(2))) if match else (athlos, 0, 0)


def _check_table(run: _Run, spec: Spec) -> None:
    derived: dict[str, set[int]] = {}
    for scenario in spec.scenarios:
        for athlos in scenario_athloses(spec, scenario):
            derived.setdefault(athlos, set()).add(scenario.requirement)
    if not spec.table_line:
        if derived:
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
                run.report.add("stale", spec.path, requirement.line, number=number, other=other.path, spec=spec.path)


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
    return f"{spec.stem}#{ident}" if qualified else ident


def _check_one_athlos(
    run: _Run,
    steps: AthlosSteps,
    tagging: Sequence[Spec],
    belonging: Mapping[tuple[str, str], Mapping[str, Scenario]],
    checked: set[tuple[str, str]],
) -> None:
    athlos, covered = steps.athlos, set()
    for step in steps.steps:
        if not step.scenario:
            continue  # free text (R3.6)
        pool = [spec for spec in tagging if not step.spec or spec.stem == step.spec]
        matches = [spec for spec in pool if step.scenario in belonging.get((spec.path, athlos), {})]
        ambiguous = not step.spec and len(tagging) > 1
        if ambiguous:
            choices = " or ".join(f'"{_step_text(spec, step.scenario, qualified=True)}"' for spec in tagging)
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
                    step=_step_text(spec, ident, qualified=len(tagging) > 1),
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
# the entry
# --------------------------------------------------------------------------------------


def check(project_root: Path, texts: Mapping) -> list[findings.Finding]:
    """Every finding of the specification check of ``project_root``, in rule order, ending with a summary.

    Raises:
        RecordError: the project's record does not parse.
        SpecError: the record's ``[spec]`` or ``[test]`` values are unusable.
    """
    report = Report(texts, project_root)
    config = read_config(project_root, texts)
    specs = tuple(
        parse_spec(report.display(path), path.read_text(encoding="utf-8", errors="replace"))
        for path in spec_files(project_root, config, texts)
    )
    if not specs:
        report.add("no-specs", "", paths=", ".join(config.paths))
        return report.findings
    measurements_path = aitna_root(project_root) / texts["measurements_file"]
    measurements = measurements_path.read_text(encoding="utf-8") if measurements_path.is_file() else ""
    run = _Run(
        project_root,
        config,
        specs,
        read_plans(project_root, report),
        measurements,
        report.display(measurements_path),
        report,
    )
    checked = _check_plans(run)
    for spec in specs:
        _check_stage(run, spec)
        _check_requirements(run, spec)
        _check_scenarios(run, spec, checked)
        _check_table(run, spec)
        _check_open(run, spec)
        _check_modified(run, spec)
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
    return parser


_COMMANDS: Mapping[str, Callable[[argparse.Namespace, Mapping], int]] = {"check": _run_check}


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point: ``check`` prints the findings and exits by the shared contract; a failure to run exits 2."""
    args = _build_parser().parse_args(argv)
    texts = _texts()
    try:
        return _COMMANDS[args.command](args, texts)
    except (SpecError, RecordError, jsondata.DataFileError, ValueError) as exc:
        message = str(exc)
        print(message if message.startswith("error:") else jsondata.fill(texts["errors"]["record"], {"exc": message}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
