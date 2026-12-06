"""A89.2: the carriers of the specification cycle — ``pipelines/spec-flow.md``, the three pipelines, the roles
and the skill ``spec`` — one test per scenario of the specification's R6 that reads a document.

The scenarios are in ``docs/specs/work-orchestration/spec-notation.spec.md``. The pipeline owns the stages and
the scale; every test here reads it, so the other carriers are held to what it says without these tests
restating it.
"""

from __future__ import annotations

import re
from pathlib import Path

_AKMON = Path(__file__).resolve().parents[2]
_PIPELINE = _AKMON / "pipelines" / "spec-flow.md"
_OTHER_PIPELINES = ("design-flow", "code-flow", "review-flow")
_ROLES = ("architect", "engineer", "review")
_SKILL = _AKMON / "skills" / "spec" / "SKILL.md"
_STAGE_HEADING = re.compile(r"^## Stage (\d+): (.+)$", re.MULTILINE)
_SCALE_ROWS = ("uncertain", "large", "medium", "small")
_SKILL_VERBS = ("explore", "propose", "apply", "verify", "land")
# Facts spec-flow owns that another carrier is tempted to repeat in a sentence: where each lives, by a phrase.
_OWNED_FACTS = {
    "the fresh start of stage 3": "fresh session",
    "that a small change takes no specification": "no specification",
}
_STAGE_LINK = re.compile(r"spec-flow\.md#(stage-\d+-[\w-]+)")


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _flat(text: str) -> str:
    """``text`` lower-cased with every run of whitespace, a line break included, as one space."""
    return " ".join(text.lower().split())


def _anchor(heading: str) -> str:
    """The anchor GitHub gives a heading: lower case, punctuation dropped, spaces to hyphens."""
    return re.sub(r"[^\w\s-]", "", heading.lower()).strip().replace(" ", "-")


def _stages(text: str) -> dict[int, dict[str, str]]:
    """``{number: {"name", "anchor", "body", "carrier", "role", "exit"}}`` for every ``## Stage <n>: <name>``."""
    matches = list(_STAGE_HEADING.finditer(text))
    stages: dict[int, dict[str, str]] = {}
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[match.end() : end]
        # the last stage ends at the next second-level heading, if any
        stop = re.search(r"^## (?!Stage )", body, re.MULTILINE)
        body = body[: stop.start()] if stop else body
        stage = {
            "name": match.group(2),
            "anchor": _anchor(match.group(0).removeprefix("## ")),
            "body": body,
        }
        for label in ("carrier", "role", "exit"):
            found = re.search(rf"^- \*\*{label.capitalize()}:\*\*\s*(.+)$", body, re.MULTILINE)
            stage[label] = found.group(1).strip() if found else ""
        stages[int(match.group(1))] = stage
    return stages


def _scale_rows(text: str) -> dict[str, str]:
    """``{scale: the row}`` of the table whose header is ``| Scale |``."""
    rows: dict[str, str] = {}
    in_table = False
    for line in text.split("\n"):
        if line.startswith("| Scale |"):
            in_table = True
        elif in_table and line.startswith("|"):
            cell = line.split("|")[1].strip().strip("*").lower()
            if cell and not set(cell) <= {"-", ":", " "}:
                rows[cell] = line
        elif in_table:
            break
    return rows


# R6.1 ----------------------------------------------------------------------------------


def test_pipeline_owns_cycle_and_scale() -> None:
    text = _read(_PIPELINE)
    stages = _stages(text)
    assert sorted(stages) == list(range(7)), "spec-flow holds stages 0 to 6, each as '## Stage <n>: <name>'"
    for number, stage in stages.items():
        assert stage["carrier"], f"stage {number} names its carrier ('- **Carrier:** …')"
        assert stage["exit"], f"stage {number} names its exit ('- **Exit:** …')"
    rows = _scale_rows(text)
    assert set(rows) == set(_SCALE_ROWS), "the scale table has one row per scale"
    for scale, row in rows.items():
        cells = [cell.strip() for cell in row.strip().strip("|").split("|")]
        assert all(cells), f"the {scale} row has every cell: scale, signal, stages, what is written"


# R6.2 ----------------------------------------------------------------------------------


def test_pipelines_link_not_restate() -> None:
    owner = _read(_PIPELINE)
    stages = _stages(owner)
    anchors = {stage["anchor"] for stage in stages.values()}
    exits = [stage["exit"] for stage in stages.values()]
    for name in _OTHER_PIPELINES:
        text = _read(_AKMON / "pipelines" / f"{name}.md")
        linked = set(_STAGE_LINK.findall(text))
        assert linked, f"{name} links to the spec-flow stage it serves"
        assert linked <= anchors, f"{name} links a stage spec-flow does not have: {sorted(linked - anchors)}"
        assert not _scale_rows(text), f"{name} restates the scale table, which spec-flow owns"
        for exit_text in exits:
            assert exit_text not in text, f"{name} restates a stage's exit: {exit_text}"
    for fact, phrase in _OWNED_FACTS.items():
        assert phrase in _flat(owner), f"spec-flow no longer says {fact}: update the test's phrase"
        for carrier in (*(f"pipelines/{name}.md" for name in _OTHER_PIPELINES), *(f"roles/{r}.md" for r in _ROLES)):
            assert phrase not in _flat(_read(_AKMON / carrier)), f"{carrier} restates {fact}: link to spec-flow"


# R6.3 ----------------------------------------------------------------------------------


def test_roles_name_stages() -> None:
    stages = _stages(_read(_PIPELINE))
    for role in _ROLES:
        text = _read(_AKMON / "roles" / f"{role}.md")
        linked = set(_STAGE_LINK.findall(text))
        owned = {
            stage["anchor"] for stage in stages.values() if re.search(rf"\b{role}\b", stage["role"], re.IGNORECASE)
        }
        assert owned, f"spec-flow gives the {role} role a stage"
        assert owned <= linked, f"the {role} role names its stages: missing {sorted(owned - linked)}"
        known = {stage["anchor"] for stage in stages.values()}
        assert linked <= known, f"the {role} role links a stage that is not there"


# R6.4 ----------------------------------------------------------------------------------


def _skill_sections(text: str) -> dict[str, str]:
    """``{verb: its section}`` for every ``### <verb>`` heading of the skill."""
    sections: dict[str, str] = {}
    matches = list(re.finditer(r"^### (\w+)\s*$", text, re.MULTILINE))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        sections[match.group(1)] = text[match.end() : end]
    return sections


def test_skill_routes_only() -> None:
    text = _read(_SKILL)
    anchors = {stage["anchor"] for stage in _stages(_read(_PIPELINE)).values()}
    sections = _skill_sections(text)
    assert set(_SKILL_VERBS) <= set(sections), "the skill has a section per verb"
    for verb in _SKILL_VERBS:
        section = sections[verb]
        stage_links = set(_STAGE_LINK.findall(section))
        assert "akmon tool spec" in section or stage_links, f"verb {verb} names a tool command or a spec-flow stage"
        assert stage_links <= anchors, f"verb {verb} links a stage spec-flow does not have"
    assert not re.search(r"\bSHALL\b", text), "the skill holds no SHALL sentence: the pipeline and the spec own rules"
    assert not _scale_rows(text), "the skill holds no scale table"


# R6.9 ----------------------------------------------------------------------------------


def _scale_row_cells(text: str, scale: str) -> list[str]:
    row = _scale_rows(text)[scale]
    return [cell.strip() for cell in row.strip().strip("|").split("|")]


def test_pipeline_large_change_spec_first() -> None:
    text = _read(_PIPELINE)
    large = " ".join(_scale_row_cells(text, "large")).lower()
    assert "accepted specification" in large
    assert "before" in large and "implementation" in large
    assert "branch" in large, "each implementation athlos branches from the target that holds the specification"


# R6.10 ---------------------------------------------------------------------------------


def test_pipeline_implement_starts_fresh() -> None:
    stage = _stages(_read(_PIPELINE))[3]
    body = stage["body"].lower()
    assert "accepted specification" in body and "committed" in body, "stage 3: the specification is committed first"
    assert "fresh session" in body and "brief" in body, "stage 3: the implementation starts fresh, from the brief"
