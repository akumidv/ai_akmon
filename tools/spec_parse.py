"""The plan-free layer of the specification check: what a specification parses into and where the files are.

``tools/spec.py`` (the check, ``show`` and ``land``) and ``tools/park/park.py`` (the hold gate) both read a
specification, and the check reads the plans through ``park``, so the part that reads no plan lives here, in a leaf
that imports neither of them: ``park`` imports this module, ``spec`` imports ``park`` and re-exports this one.
Stdlib and the shared ``common`` package only; nothing happens at import time but the path of the tree root
being put on ``sys.path``.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

# The tree root, so the shared ``common`` package resolves from the mounted tree and from a materialized
# copy alike (the way ``tasks/archive.py`` reaches it).
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from common import jsondata
from common.project_root import aitna_root
from common.record import read_akmon_toml_strict

_RECORD_FILE = ".akmon.toml"
_ATHLOS_ID = r"(?:[A-Z]\d+|_T\d+)\.\d+"
# ``### R<n>[-<name>] — …``: the number, the name as written after its ``-`` (``None`` when there is no ``-``), the rest
REQUIREMENT_HEAD = re.compile(r"^###\s+R(\d+)(?:-(\S*))?(?![\w-])(.*)$")
# a requirement's short name: 2 to 4 lowercase words joined by ``-``, the first starting with a letter (§4.3)
NAME_FORM = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+){1,3}$")
REQUIREMENT_BODY = re.compile(r"^ — (.+)$")
_SCENARIO_HEAD = re.compile(r"^- \*\*R(\d+)\.(\d+)\b")
_SCENARIO_TITLE = re.compile(r"^- \*\*R\d+\.\d+\s*—\s*(.*?)\.?\*\*")
DESIGN_LINK = re.compile(r"Design:\s*\[[^\]]*\]\(([^)\s]+)\)")
_DELTA_NAME = re.compile(r"^(.+)\.((?:[A-Z]\d+|_T\d+)\.\d+)\.delta\.spec\.md$")
DELTA_SUFFIX = ".delta.spec.md"
_STAGE_LINE = re.compile(r"^>\s*\*\*Stage:\s*([^.*]*?)\s*\.?\*\*")
TABLE_HEADER = re.compile(r"^\|\s*Athlos\s*\|")
_TABLE_ROW = re.compile(rf"^\|\s*({_ATHLOS_ID})\b[^|]*\|([^|]*)\|")
_REQUIREMENT_RANGE = re.compile(r"R(\d+)(?:\.\d+)?(?:\s*[\u2013-]\s*R(\d+)(?:\.\d+)?)?")
_OPEN_MARKER = re.compile(r"\[OPEN\s+(D-[A-Za-z0-9][\w-]*)")
CODE_SPAN = re.compile(r"`[^`]*`")
_ATHLOS_PIECE = re.compile(rf"({_ATHLOS_ID})(?:\s*[\u2013-]\s*({_ATHLOS_ID}))?")
_ATHLOS_SPLIT = re.compile(r"\s*,\s*|\s+and\s+")
ATHLOS_PARTS = re.compile(r"^((?:[A-Z]\d+|_T\d+))\.(\d+)$")
MARKER = re.compile(r"^(ADDED|MODIFIED|REMOVED)(?: \((.+)\))?$", re.DOTALL)
_GROUND_PART = re.compile(r"^ground (.+)$", re.DOTALL)
_TEST_TAIL = re.compile(r"\bTests?:\s*(.*)$")
_TAIL_TAG = re.compile(r"\s·\s+([^·`]+)$")
_BACKTICKED = re.compile(r"`([^`]+)`")
_REFERENCE = re.compile(r"^(unit|twin|conf|live)(?:\s+(.*))?$")


class SpecError(Exception):
    """The check cannot run: the record, the root or the paths are unusable. The message is one line."""


def spec_texts() -> dict:
    """The tool's texts (``spec.json``), read on the call that needs them."""
    return jsondata.read(Path(__file__).parent / "spec.json")


@dataclass(frozen=True)
class Reference:
    """One test reference of a scenario: its kind, the text after the kind, and the item as written."""

    kind: str
    target: str
    raw: str


@dataclass(frozen=True)
class Requirement:
    """A ``### R<n>`` line: its marker as written (``""`` when absent) and its athloses as groups.

    ``ground`` is the decision the requirement comes from: the one an ``ADDED (<decision>)`` marker names, or the
    one a landed requirement keeps as ``· ground <decision>`` (D-A89-LAND-GROUND); ``ground`` is no marker.
    A group is one list element of the athlos part; a range expands to its group's every athlos.
    ``malformed`` marks a line that does not read ``### R<n> — <title> ...``; ``athlos_error`` an
    athlos part that does not parse. ``name`` is the short name written after ``R<n>-`` (``""`` when none is).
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
    ground: str = ""
    name: str = ""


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
    """What the record says the check needs.

    The specification globs, the ``[test] root``, the ground rule, the default branch (``[git] default_branch``,
    ``""`` when the record names none) and the test runner (``[test].runner``, ``""`` when the record names none).
    """

    paths: tuple[str, ...]
    test_root: str
    require_ground: bool = True
    default_branch: str = ""
    runner: str = ""


# --------------------------------------------------------------------------------------
# parsing a specification
# --------------------------------------------------------------------------------------


def visible_lines(text: str) -> list[tuple[int, str]]:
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
    first, last = ATHLOS_PARTS.match(start), ATHLOS_PARTS.match(end)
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


def split_top_level(text: str, separator: str = " · ") -> list[str]:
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
    match = MARKER.match(marker)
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


def parse_requirement(number: int, line: int, text: str, rest: str, name: str = "") -> Requirement:
    """The ``### R<n>[-<name>]`` line at ``line`` (``rest`` is what follows its token) as a requirement.

    A ``ground <decision>`` part, which landing leaves where ``ADDED (<decision>)`` stood, is the ground and no
    marker, wherever it stands among the parts after the title.
    """
    body = REQUIREMENT_BODY.match(rest)
    if body is None:
        return Requirement(number, line, text, malformed=True, name=name)
    title, *after = split_top_level(body.group(1))
    grounds = [found.group(1) for part in after if (found := _GROUND_PART.match(part))]
    parts = [title, *(part for part in after if not _GROUND_PART.match(part))]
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
        ground=marker_ground(marker) or (grounds[0] if grounds else ""),
        name=name,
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
    lines = visible_lines(text)
    stage, stage_line, table_line = "", 0, 0
    requirements: list[Requirement] = []
    scenarios: list[Scenario] = []
    table: list[TableRow] = []
    opens: list[tuple[int, str]] = []
    design = ""
    for index, (number, line) in enumerate(lines):
        head, scenario = REQUIREMENT_HEAD.match(line), _SCENARIO_HEAD.match(line)
        if head:
            requirements.append(parse_requirement(int(head.group(1)), number, line, head.group(3), head.group(2) or ""))
        elif scenario:
            scenarios.append(_parse_scenario(scenario, number, _scenario_text(lines, index)))
        elif not stage and not requirements and (found := _STAGE_LINE.match(line)):
            stage, stage_line = found.group(1), number
        if not requirements and not design and (link := DESIGN_LINK.search(line)):
            design = link.group(1)
        if TABLE_HEADER.match(line):
            table_line = number
        elif row := _TABLE_ROW.match(line):
            table.append(TableRow(number, row.group(1), _requirement_numbers(row.group(2))))
        opens.extend((number, code) for code in _OPEN_MARKER.findall(CODE_SPAN.sub("", line)))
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
    return name.endswith(DELTA_SUFFIX)


def marker_ground(marker: str) -> str:
    """The ground an ``ADDED (<ground>)`` marker names, or ``""`` for any other marker."""
    match = MARKER.match(marker)
    return match.group(2) if match and match.group(1) == "ADDED" and match.group(2) else ""


def display_path(path: Path, root: Path) -> str:
    """``path`` from the project root, or as it is when it lies outside it (a main checkout's ergon)."""
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return str(path)


def requirement_token(requirement: Requirement) -> str:
    """``R<n>-<name>``, the requirement's token, or ``R<n>`` while it has no name (§4.3)."""
    return f"R{requirement.number}-{requirement.name}" if requirement.name else f"R{requirement.number}"


def resolve_name(written: str, known: Iterable[str]) -> str:
    """The longest known name ``written`` is, or starts with before a ``-``; ``""`` when none is (§4.3 rule 3).

    So prose such as ``x#R2-keeps-ground-related`` resolves to ``keeps-ground``, no false failure.
    """
    fitting = [name for name in known if name and (written == name or written.startswith(f"{name}-"))]
    return max(fitting, key=len) if fitting else ""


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


def record_path(project_root: Path) -> Path:
    """The project's record, ``<dev root>/.akmon.toml``, which ``read_config`` reads."""
    return aitna_root(project_root) / _RECORD_FILE


def read_config(project_root: Path, texts: Mapping) -> SpecConfig:
    """``[spec] paths``, ``require_ground``, ``[test] root`` and ``[test].runner``, ``[git] default_branch``: strictly.

    Raises:
        RecordError: the record does not parse.
        SpecError: a value has the wrong type.
    """
    record = read_akmon_toml_strict(record_path(project_root))
    spec_table = record.get("spec", {})
    paths = spec_table.get("paths", texts["default_paths"]) if isinstance(spec_table, dict) else None
    if not isinstance(paths, list) or not all(isinstance(path, str) for path in paths):
        raise SpecError(jsondata.fill(texts["errors"]["paths"], {"value": repr(paths)}))
    test_table = record.get("test", {})
    test_root = test_table.get("root", "") if isinstance(test_table, dict) else ""
    if not isinstance(test_root, str):
        raise SpecError(jsondata.fill(texts["errors"]["test_root"], {"value": repr(test_root)}))
    runner = test_table.get("runner", "") if isinstance(test_table, dict) else ""
    if not isinstance(runner, str):
        raise SpecError(jsondata.fill(texts["errors"]["runner"], {"value": repr(runner)}))
    require_ground = spec_table.get("require_ground", True)
    if not isinstance(require_ground, bool):
        raise SpecError(jsondata.fill(texts["errors"]["require_ground"], {"value": repr(require_ground)}))
    git_table = record.get("git", {})
    default_branch = git_table.get("default_branch", "") if isinstance(git_table, dict) else None
    if not isinstance(default_branch, str):
        raise SpecError(jsondata.fill(texts["errors"]["default_branch"], {"value": repr(default_branch)}))
    return SpecConfig(tuple(paths), test_root.strip("/"), require_ground, default_branch.strip(), runner)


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


# --------------------------------------------------------------------------------------
# ready: the specifications an athlos waits for
# --------------------------------------------------------------------------------------


def unaccepted_specs(project_root: Path, texts: Mapping, athlos: str) -> list[str]:
    """One sentence for each specification that tags ``athlos`` and is neither ``accepted`` nor ``landed``.

    It reads the specification files only, not the plans, so ``park hold`` can ask it for the ready rule of an
    athlos (design section 5, R6.7).

    Raises:
        RecordError: the project's record does not parse.
        SpecError: the record's ``[spec]`` or ``[test]`` values are unusable.
    """
    config = read_config(project_root, texts)
    reasons = []
    for path in spec_files(project_root, config, texts):
        spec = parse_spec(display_path(path, project_root), path.read_text(encoding="utf-8", errors="replace"))
        if athlos in tagged_athloses(spec) and spec.stage not in ("accepted", "landed"):
            filled = {"spec": spec.path, "stage": spec.stage or "without a stage"}
            reasons.append(jsondata.fill(texts["ready"]["unaccepted"], filled))
    return reasons
