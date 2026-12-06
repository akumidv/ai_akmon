#!/usr/bin/env python3
"""The specification check: ``akmon tool spec check``, and the way back from a test: ``spec show --test``.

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
the JavaScript twin shares them. Stdlib-only; it reads, never writes, and never runs git.

    python3 tools/spec.py check [--root DIR] [--strict]
    python3 tools/spec.py show --test <file>::<name> [--root DIR]
"""

from __future__ import annotations

import argparse
import posixpath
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
_SCENARIO_TITLE = re.compile(r"^- \*\*R\d+\.\d+\s*—\s*(.*?)\.?\*\*")
_DESIGN_LINK = re.compile(r"Design:\s*\[[^\]]*\]\(([^)\s]+)\)")
_DELTA_NAME = re.compile(r"^(.+)\.((?:[A-Z]\d+|_T\d+)(?:\.\d+)?)\.delta\.spec\.md$")
_DELTA_SUFFIX = ".delta.spec.md"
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
_NO_HINT = "<the path from the project root>"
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
    title: str = ""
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
    title: str = ""


@dataclass(frozen=True)
class TableRow:
    """A row of the ``| Athlos | Requirements |`` table: its athlos and the requirement numbers it lists."""

    line: int
    athlos: str
    requirements: frozenset[int]


@dataclass(frozen=True)
class Spec:
    """One specification file as parsed: stage, requirements, scenarios, table and open markers.

    A delta (``<subject>.<id>.delta.spec.md``) parses alike: ``delta`` is its ``<id>`` (``""`` for a
    specification), ``subject`` the file name of the specification it changes; ``family`` is the stem a
    step qualifies an id with, the specification's for both. ``design`` is the header's ``Design:`` link
    as written (``""`` when there is none).
    """

    path: str
    stem: str
    stage: str
    stage_line: int
    requirements: tuple[Requirement, ...]
    scenarios: tuple[Scenario, ...]
    table: tuple[TableRow, ...]
    table_line: int
    opens: tuple[tuple[int, str], ...]
    design: str = ""
    delta: str = ""
    subject: str = ""
    family: str = ""


@dataclass(frozen=True)
class SpecConfig:
    """What the record says the check needs: the specification globs, the ``[test] root`` and the ground rule."""

    paths: tuple[str, ...]
    test_root: str
    require_ground: bool = True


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
    title = parts[0]
    marker, athlos_text = "", ""
    if len(parts) == 2 and _athlos_groups_or_none(parts[1]) is not None:  # noqa: PLR2004 — title, athloses: a landed line
        athlos_text = parts[1]
    elif len(parts) >= 2:  # noqa: PLR2004
        marker = parts[1]
        athlos_text = " · ".join(parts[2:])
    groups = _athlos_groups_or_none(athlos_text) if athlos_text else ()
    return Requirement(
        number,
        line,
        text,
        marker,
        athlos_text,
        title,
        groups or (),
        athlos_error=bool(athlos_text) and groups is None,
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
    title = _SCENARIO_TITLE.match(text)
    return Scenario(
        int(match.group(1)), int(match.group(2)), line, _parse_references(body), tag, title.group(1) if title else ""
    )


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
    design = ""
    for index, (number, line) in enumerate(lines):
        head, scenario = _REQUIREMENT_HEAD.match(line), _SCENARIO_HEAD.match(line)
        if head:
            requirements.append(_parse_requirement(int(head.group(1)), number, line, head.group(2)))
        elif scenario:
            scenarios.append(_parse_scenario(scenario, number, _scenario_text(lines, index)))
        elif not stage and not requirements and (found := _STAGE_LINE.match(line)):
            stage, stage_line = found.group(1), number
        if not requirements and not design and (link := _DESIGN_LINK.search(line)):
            design = link.group(1)
        if _TABLE_HEADER.match(line):
            table_line = number
        elif row := _TABLE_ROW.match(line):
            table.append(TableRow(number, row.group(1), _requirement_numbers(row.group(2))))
        opens.extend((number, code) for code in _OPEN_MARKER.findall(_CODE_SPAN.sub("", line)))
    name = Path(path).name
    stem = name.removesuffix(".md")
    delta = _DELTA_NAME.match(name)
    subject = f"{delta.group(1)}.spec.md" if delta else ""
    return Spec(
        path,
        stem,
        stage,
        stage_line,
        tuple(requirements),
        tuple(scenarios),
        tuple(table),
        table_line,
        tuple(opens),
        design,
        delta.group(2) if delta else "",
        subject,
        subject.removesuffix(".md") if delta else stem,
    )


def is_delta_name(name: str) -> bool:
    """Whether a file name ends as a delta's does, ``.delta.spec.md``, parsed or not."""
    return name.endswith(_DELTA_SUFFIX)


def _is_delta(spec: Spec) -> bool:
    return is_delta_name(Path(spec.path).name)


def marker_ground(marker: str) -> str:
    """The ground an ``ADDED (<ground>)`` marker names, or ``""`` for any other marker."""
    match = _MARKER.match(marker)
    return match.group(2) if match and match.group(1) == "ADDED" and match.group(2) else ""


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
    require_ground = spec_table.get("require_ground", True)
    if not isinstance(require_ground, bool):
        raise SpecError(jsondata.fill(texts["errors"]["require_ground"], {"value": repr(require_ground)}))
    return SpecConfig(tuple(paths), test_root.strip("/"), require_ground)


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
    landed = spec.stage == "landed" and not _is_delta(spec)
    if requirement.marker and not marker_is_valid(requirement.marker):
        run.report.add("marker", spec.path, requirement.line, number=requirement.number, marker=requirement.marker)
    elif requirement.marker == "ADDED" and not landed and not _is_delta(spec):
        rule = "ground-missing" if run.config.require_ground else "ground-waiting"
        run.report.add(rule, spec.path, requirement.line, number=requirement.number)
    elif requirement.marker and landed:
        run.report.add(
            "landed-marker", spec.path, requirement.line, number=requirement.number, marker=requirement.marker
        )
    elif not requirement.marker and not landed:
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


def _step_matches(
    step: Step, athlos: str, tagging: Sequence[Spec], belonging: Mapping[tuple[str, str], Mapping[str, Scenario]]
) -> list[Spec]:
    """The specifications whose scenarios of ``athlos`` hold the step's id; within one family, the delta's (R8.1)."""
    pool = [spec for spec in tagging if not step.spec or spec.family == step.spec]
    matches = [spec for spec in pool if step.scenario in belonging.get((spec.path, athlos), {})]
    if len(matches) > 1 and len(_families(matches)) == 1:
        return [spec for spec in matches if spec.delta] or matches
    return matches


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
        matches = _step_matches(step, athlos, tagging, belonging)
        ambiguous = not step.spec and len(families) > 1
        if ambiguous:
            choices = " or ".join(f'"{family}#{step.scenario}"' for family in families)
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


def _run_show(args: argparse.Namespace, texts: Mapping) -> int:
    root, notice = resolve_project_root(args.root)
    if notice:
        raise SpecError(jsondata.fill(texts["errors"]["root"], {"notice": notice}))
    lines = show_test(root, args.test, texts)
    if not lines:
        paths = ", ".join(read_config(root, texts).paths)
        print(jsondata.fill(texts["show"]["not_found"], {"test": args.test, "paths": paths}))
        return 1
    print("\n".join(lines))
    return 0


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
    show = commands.add_parser(
        "show", parents=[common], help="Show the scenario a test serves and its intent.", allow_abbrev=False
    )
    show.add_argument(
        "--test", required=True, metavar="FILE::NAME", help="The test, written from the project root as in a reference."
    )
    return parser


_COMMANDS: Mapping[str, Callable[[argparse.Namespace, Mapping], int]] = {"check": _run_check, "show": _run_show}


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point: ``check`` exits by the findings contract, ``show`` 1 when no scenario names the test.

    A failure to run exits 2.
    """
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
