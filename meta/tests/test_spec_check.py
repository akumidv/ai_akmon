"""A89.1, A89.3: ``tools/spec.py`` — the specification check, one test per scenario of the spec's R1 to R9.

The scenarios are in ``docs/specs/work-orchestration/spec-notation.spec.md``. Each test builds a small
project in a temporary folder (an ``AGENTS.md``-less ``_aitna`` layout with a record, specification
files and, where the rule reads plans, an ergon) and runs the check on it.
"""

from __future__ import annotations

import ast
import importlib.util
import re
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

import pytest

from common import findings as findings_module
from common.record import read_akmon_toml_strict

_AKMON = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location("spec_tool", _AKMON / "tools" / "spec.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # a dataclass resolves its module by name
    spec.loader.exec_module(module)
    return module


spec_tool = _load()
TEXTS = spec_tool.spec_texts()

RECORD = "_aitna/.akmon.toml"
MEASUREMENTS = "_aitna/MEASUREMENTS.md"
TEST_FILE = "tests/test_x.py"
GOOD_TEST = f"{TEST_FILE}::test_a"
DEFAULT_BODY = f"""### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The check SHALL do one.

- **R1.1 — first.** GIVEN a · WHEN b · THEN c. Test: `unit {GOOD_TEST}`.
"""


@pytest.fixture(autouse=True)
def _isolated_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep git inside the test's own folder: no outer repository, no inherited git environment."""
    for variable in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))


def _spec_text(
    body: str = DEFAULT_BODY, stage: str = "accepted", table: str | None = "| A9.1 the athlos | R1 |"
) -> str:
    lines = [f"# Specification — a test\n\n> **Stage: {stage}.** Design: none.\n\n{body}"]
    if table is not None:
        lines.append(f"\n| Athlos | Requirements |\n|---|---|\n{table}\n")
    return "".join(lines)


def _plan_text(athloses: tuple[str, ...]) -> str:
    rows = "\n".join(f"- {athlos} · the athlos · tasks A9 · result: done" for athlos in athloses)
    return f"---\nid: A9\nname: demo\ntitle: demo\ntasks: A9\n---\n# Plan\n\n## Athlos\n\n{rows}\n"


def _athlos_text(steps: tuple[str, ...]) -> str:
    lines = "\n".join(steps)
    return f"---\nid: A9\nname: demo\nnext: x\n---\n\n## Steps\n\n{lines}\n"


def _write(root: Path, name: str, text: str) -> None:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _project(
    root: Path,
    *,
    specs: dict[str, str] | None = None,
    steps: dict[str, tuple[str, ...]] | None = None,
    files: dict[str, str] | None = None,
) -> Path:
    """A project: specs under ``docs/specs/``, the ergon ``A9-demo`` when ``steps`` is given, other files as named.

    ``files`` may carry the record (``RECORD``) and the measurements file (``MEASUREMENTS``) by their paths.
    """
    _write(root, RECORD, "")
    for name, text in (specs if specs is not None else {"a.spec.md": _spec_text()}).items():
        _write(root, f"docs/specs/{name}", text)
    _write(root, TEST_FILE, "def test_a():\n    pass\n")
    for name, text in (files or {}).items():
        _write(root, name, text)
    if steps is not None:
        ergon = "_aitna/.ergon/A9-demo"
        _write(root, f"{ergon}/PLAN.md", _plan_text(tuple(steps)))
        for athlos, athlos_steps in steps.items():
            _write(root, f"{ergon}/{athlos.rpartition('.')[2]}/ATHLOS.md", _athlos_text(athlos_steps))
    return root


def _check(root: Path) -> list[findings_module.Finding]:
    return spec_tool.check(root, TEXTS)


def _codes(found: list[findings_module.Finding]) -> list[str]:
    return [item.code for item in found]


def _errors(found: list[findings_module.Finding]) -> list[findings_module.Finding]:
    return [item for item in found if item.severity == "error"]


def _with(found: list[findings_module.Finding], rule: str) -> list[findings_module.Finding]:
    return [item for item in found if item.code == f"spec.{rule}"]


# R1 ------------------------------------------------------------------------------------


def test_requirement_without_scenario(tmp_path: Path) -> None:
    body = DEFAULT_BODY + "\n### R2-rule-2 — Two · ADDED · A9.1\n\nThe check SHALL do two.\n"
    found = _check(_project(tmp_path, specs={"a.spec.md": _spec_text(body)}))
    [finding] = _with(found, "requirement-no-scenario")
    assert "R2" in finding.message
    assert findings_module.exit_code(found) == 1


def test_scenario_without_test(tmp_path: Path) -> None:
    body = DEFAULT_BODY + "- **R1.2 — second.** GIVEN a · WHEN b · THEN c.\n"
    found = _check(_project(tmp_path, specs={"a.spec.md": _spec_text(body)}))
    [finding] = _with(found, "scenario-no-test")
    assert "R1.2" in finding.message


# R2 ------------------------------------------------------------------------------------


def _missing_test_project(root: Path, mark: str) -> Path:
    body = DEFAULT_BODY.replace(GOOD_TEST, f"{TEST_FILE}::test_missing")
    return _project(root, specs={"a.spec.md": _spec_text(body)}, steps={"A9.1": (f"- [{mark}] R1.1",)})


def test_checked_step_missing_test(tmp_path: Path) -> None:
    found = _check(_missing_test_project(tmp_path, "x"))
    [finding] = _with(found, "test-missing")
    assert "test_missing" in finding.message


def test_unchecked_step_exempt(tmp_path: Path) -> None:
    assert _errors(_check(_missing_test_project(tmp_path, " "))) == []


def test_existing_tests_pass(tmp_path: Path) -> None:
    body = """### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The check SHALL do one.

- **R1.1 — unit.** Test: `unit tests/test_x.py::test_a`.
- **R1.2 — twin.** Test: `unit tests/test_x.py::test_a`; `twin js/x.test.mjs::covers a case`; `twin`.
- **R1.3 — conf.** Test: `conf conformance/scenario.toml` (exists).
"""
    files = {"js/x.test.mjs": 'test("covers a case", () => {});\n', "conformance/scenario.toml": "id = 1\n"}
    steps = {"A9.1": ("- [x] R1.1", "- [x] R1.2", "- [x] R1.3")}
    found = _check(_project(tmp_path, specs={"a.spec.md": _spec_text(body)}, steps=steps, files=files))
    assert _errors(found) == []


def _live_project(root: Path, reference: str, mark: str, measurements: str = "") -> Path:
    body = DEFAULT_BODY.replace(f"unit {GOOD_TEST}", reference)
    return _project(
        root,
        specs={"a.spec.md": _spec_text(body)},
        steps={"A9.1": (f"- [{mark}] R1.1",)},
        files={MEASUREMENTS: measurements} if measurements else None,
    )


def test_live_needs_measurement_row(tmp_path: Path) -> None:
    row = "- M12 · a probe on a named version · 2026-09 · probe\n"
    assert _with(_check(_live_project(tmp_path / "a", "live M12", "x")), "live-row")
    assert _errors(_check(_live_project(tmp_path / "b", "live M12", "x", row))) == []
    assert _with(_check(_live_project(tmp_path / "c", "live M<n>", "x", row)), "live-row")
    assert _errors(_check(_live_project(tmp_path / "d", "live M<n>", " "))) == []
    assert _errors(_check(_live_project(tmp_path / "e", "live M12", " "))) == []


# R3 ------------------------------------------------------------------------------------


def test_scenario_without_step(tmp_path: Path) -> None:
    found = _check(_project(tmp_path, steps={"A9.1": ("- [ ] register the tool",)}))
    [finding] = _with(found, "step-missing")
    assert "R1.1" in finding.message
    assert "A9.1" in finding.message
    assert "ATHLOS.md" in finding.message
    assert "- [ ] R1.1" in finding.fix


def test_step_without_scenario(tmp_path: Path) -> None:
    found = _check(_project(tmp_path, steps={"A9.1": ("- [ ] R1.1", "- [ ] R7.7")}))
    [finding] = _with(found, "step-unknown")
    assert "R7.7" in finding.message
    assert finding.target.endswith("ATHLOS.md:" + str(_step_line(found)))


def _step_line(found: list[findings_module.Finding]) -> int:
    return int(_with(found, "step-unknown")[0].target.rpartition(":")[2])


def test_tag_resolution() -> None:
    body = """### R1-rule-1 — One · ADDED · A9.1, A9.2

The check SHALL do one.

- **R1.1 — untagged: the first athlos.** Test: `unit a.py::test_a`.
- **R1.2 — tagged.** Test: `unit a.py::test_a`. · A9.2

### R2-rule-2 — Two · ADDED · A9.1\u2013A9.3

The check SHALL do two.

- **R2.1 — a range: every athlos in it.** Test: `unit a.py::test_a`.
"""
    parsed = spec_tool.parse_spec("a.spec.md", _spec_text(body))
    resolved = {spec_tool.scenario_id(item): spec_tool.scenario_athloses(parsed, item) for item in parsed.scenarios}
    assert resolved == {"R1.1": ("A9.1",), "R1.2": ("A9.2",), "R2.1": ("A9.1", "A9.2", "A9.3")}
    assert spec_tool.parse_athlos_groups("A88.1\u2013A88.2 and A5.1") == (("A88.1", "A88.2"), ("A5.1",))
    assert spec_tool.parse_athlos_groups("A88.1-A88.3") == (("A88.1", "A88.2", "A88.3"),)
    with pytest.raises(ValueError, match="not an athlos"):
        spec_tool.parse_athlos_groups("A88")


def test_table_matches_tags(tmp_path: Path) -> None:
    found = _check(_project(tmp_path / "a", specs={"a.spec.md": _spec_text(table="| A9.1 the athlos | R2 |")}))
    [finding] = _with(found, "table")
    assert "A9.1" in finding.message
    assert "R1" in finding.fix
    assert _with(_check(_project(tmp_path / "b")), "table") == []
    missing = _check(_project(tmp_path / "c", specs={"a.spec.md": _spec_text(table=None)}))
    assert _with(missing, "table-missing")


def test_unknown_athlos(tmp_path: Path) -> None:
    body = DEFAULT_BODY.replace("A9.1", "A7.1")
    found = _check(
        _project(
            tmp_path,
            specs={"a.spec.md": _spec_text(body, table="| A7.1 the athlos | R1 |")},
            steps={"A9.1": ("- [ ] free text",)},
        )
    )
    [finding] = _with(found, "athlos-unknown")
    assert "A7.1" in finding.message


def test_free_text_step(tmp_path: Path) -> None:
    steps = {"A9.1": ("- [ ] R1.1", "- [ ] register the tool", "- [x] Read the docs", "- [ ] move a document")}
    assert _errors(_check(_project(tmp_path / "a", steps=steps))) == []
    odd = {"A9.1": ("- [ ] R1.1", "- [ ] R9 something")}
    assert _with(_check(_project(tmp_path / "b", steps=odd)), "step-unknown")


def test_ambiguous_id(tmp_path: Path) -> None:
    specs = {"a.spec.md": _spec_text(), "b.spec.md": _spec_text()}
    bare = _check(_project(tmp_path / "a", specs=specs, steps={"A9.1": ("- [ ] R1.1",)}))
    [finding] = _with(bare, "step-ambiguous")
    assert "a.spec#R1.1" in finding.fix
    assert "b.spec#R1.1" in finding.fix
    qualified = {"A9.1": ("- [ ] a.spec#R1.1", "- [ ] b.spec#R1.1")}
    assert _errors(_check(_project(tmp_path / "b", specs=specs, steps=qualified))) == []


# R4 ------------------------------------------------------------------------------------


def test_step_before_acceptance(tmp_path: Path) -> None:
    found = _check(
        _project(tmp_path, specs={"a.spec.md": _spec_text(stage="proposed")}, steps={"A9.1": ("- [x] R1.1",)})
    )
    [finding] = _with(found, "step-unaccepted")
    assert "proposed" in finding.message
    unchecked = _project(
        tmp_path / "u", specs={"a.spec.md": _spec_text(stage="proposed")}, steps={"A9.1": ("- [ ] R1.1",)}
    )
    assert _errors(_check(unchecked)) == []


_LANDED_BODY = f"""### R1-rule-1 — One · A9.1

The check SHALL do one.

- **R1.1 — first.** Test: `unit {GOOD_TEST}`.
"""


def test_landed_keeps_no_marker(tmp_path: Path) -> None:
    found = _check(_project(tmp_path / "a", specs={"a.spec.md": _spec_text(stage="landed")}))
    assert _with(found, "landed-marker")
    clean = _check(_project(tmp_path / "b", specs={"a.spec.md": _spec_text(_LANDED_BODY, stage="landed")}))
    assert _errors(clean) == []


def test_landed_needs_every_test(tmp_path: Path) -> None:
    body = _LANDED_BODY.replace(GOOD_TEST, f"{TEST_FILE}::test_missing")
    found = _check(_project(tmp_path, specs={"a.spec.md": _spec_text(body, stage="landed")}))
    [finding] = _with(found, "test-missing")
    assert "test_missing" in finding.message


def test_markers() -> None:
    valid = [
        "ADDED",
        "ADDED (D-A89-STATE (a))",
        "MODIFIED (ADR 0004: the rung · decided by the binding)",
        "REMOVED (the old rule)",
    ]
    invalid = ["", "ADDED?", "MODIFIED", "REMOVED", "CHANGED (x)", "MODIFIED ()", "ADDED (unbalanced", "added"]
    assert all(spec_tool.marker_is_valid(marker) for marker in valid)
    assert not any(spec_tool.marker_is_valid(marker) for marker in invalid)
    parsed = spec_tool.parse_spec(
        "a.spec.md",
        "### R1-rule-1 — T · MODIFIED (the rule · of (the other) doc) · A9.1\n### R2-rule-2 — T · WRONG · A9.1\n",
    )
    assert [item.marker for item in parsed.requirements] == ["MODIFIED (the rule · of (the other) doc)", "WRONG"]
    assert parsed.requirements[0].groups == (("A9.1",),)


def test_marker_findings(tmp_path: Path) -> None:
    body = DEFAULT_BODY.replace("ADDED", "WRONG")
    found = _check(_project(tmp_path, specs={"a.spec.md": _spec_text(body)}))
    [finding] = _with(found, "marker")
    assert "WRONG" in finding.message


def _modified_specs(stage: str) -> dict[str, str]:
    modifying = DEFAULT_BODY.replace("ADDED (D-X (a))", "MODIFIED (a.spec R1: the first rule)")
    return {"a.spec.md": _spec_text(), "b.spec.md": _spec_text(modifying, stage=stage)}


def test_modified_marks_stale(tmp_path: Path) -> None:
    found = _check(_project(tmp_path / "a", specs=_modified_specs("accepted")))
    [finding] = _with(found, "stale")
    assert finding.severity == "warn"
    assert "a.spec.md" in finding.message
    assert findings_module.exit_code(found) == 0
    landed = _modified_specs("landed")
    landed["b.spec.md"] = _spec_text(_LANDED_BODY, stage="landed")
    assert _with(_check(_project(tmp_path / "b", specs=landed)), "stale") == []


def test_open_marker(tmp_path: Path) -> None:
    body = DEFAULT_BODY + "\nThe window is [OPEN D-WINDOW: how long?] and `[OPEN D-IGNORED: in code]`.\n"
    accepted = _check(_project(tmp_path / "a", specs={"a.spec.md": _spec_text(body)}))
    [finding] = _with(accepted, "open-marker")
    assert "D-WINDOW" in finding.message
    proposed = _check(_project(tmp_path / "b", specs={"a.spec.md": _spec_text(body, stage="proposed")}))
    [listed] = _with(proposed, "open-listed")
    assert listed.severity == "warn"
    assert _with(proposed, "open-marker") == []
    assert findings_module.exit_code(proposed) == 0


# R5 ------------------------------------------------------------------------------------


def test_registered_in_check_table() -> None:
    record = read_akmon_toml_strict(_AKMON / "meta" / ".akmon.toml")
    assert record["check"]["spec"] == "python3 tools/spec.py check"


def test_track_specs_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    # The plans are the developer's machine: the track passes on the specifications alone, as in CI.
    monkeypatch.setattr(spec_tool, "read_plans", lambda project_root, report: None)
    found = _check(_AKMON)
    assert _errors(found) == []
    assert any(item.code == "spec.summary" for item in found)


def test_finding_names_fix(tmp_path: Path) -> None:
    body = "\n" + DEFAULT_BODY + "\n### R2-rule-2 — Two · ADDED · A9.1\n\nThe check SHALL do two.\n"
    found = _check(_project(tmp_path, specs={"a.spec.md": _spec_text(body)}))
    [finding] = _with(found, "requirement-no-scenario")
    file, _, line = finding.target.rpartition(":")
    text = (tmp_path / file).read_text(encoding="utf-8").split("\n")
    assert file == "docs/specs/a.spec.md"
    assert text[int(line) - 1].startswith("### R2-")
    assert 'add a line "- **R2.1 — ' in finding.fix
    assert all(item.fix for item in found)
    rendered = findings_module.render(finding)
    assert "spec.requirement-no-scenario" in rendered
    assert "docs/specs/a.spec.md" in rendered


def test_reference_from_project_root(tmp_path: Path) -> None:
    absolute = f"/home/me/repo/{TEST_FILE.replace('tests/', 'meta/tests/')}::test_a"
    body = f"""### R1-rule-1 — One · A9.1

The check SHALL do one.

- **R1.1 — from the root.** Test: `unit meta/tests/test_x.py::test_a`.
- **R1.2 — bare, with the record's root.** Test: `unit test_x.py::test_a`.
- **R1.3 — absolute.** Test: `unit {absolute}`.
"""
    found = _check(
        _project(
            tmp_path,
            specs={"a.spec.md": _spec_text(body, stage="landed", table="| A9.1 the athlos | R1 |")},
            files={RECORD: '[test]\nroot = "meta/tests"\n', "meta/tests/test_x.py": "def test_a():\n    pass\n"},
        )
    )
    [finding] = _errors(found)
    assert finding.code == "spec.reference-absolute"
    assert "R1.3" in finding.message
    assert "meta/tests/test_x.py" in finding.fix
    without_root = _check(
        _project(
            tmp_path / "other",
            specs={"a.spec.md": _spec_text(body, stage="landed")},
            files={"meta/tests/test_x.py": ""},
        )
    )
    assert [item.code for item in _errors(without_root)].count("spec.reference-bare") == 1


def test_no_plans_skips_plan_rules(tmp_path: Path) -> None:
    body = (
        DEFAULT_BODY.replace(GOOD_TEST, f"{TEST_FILE}::test_missing")
        + "\n### R2-rule-2 — Two · ADDED · A9.1\n\nSHALL.\n"
    )
    found = _check(_project(tmp_path, specs={"a.spec.md": _spec_text(body, table="| A9.1 the athlos | R1 |")}))
    [skipped] = _with(found, "plans-skipped")
    assert "steps-against-scenarios" in skipped.message
    assert "declared-athlos" in skipped.message
    assert skipped.severity == "ok"
    assert _with(found, "athlos-unknown") == []
    assert _with(found, "step-missing") == []
    assert _with(found, "test-missing") == []  # no plans: every step reads as unchecked
    assert _with(found, "requirement-no-scenario")  # the other rules still run


# R7 ------------------------------------------------------------------------------------


def _design_link(text: str) -> str:
    header = text.split("\n### ", 1)[0]
    match = re.search(r"Design:\s*\[[^\]]*\]\(([^)]+)\)", header)
    return match.group(1) if match else ""


def test_specs_live_in_docs_specs() -> None:
    assert sorted((_AKMON / "docs" / "design").rglob("*.spec.md")) == []
    specs = sorted((_AKMON / "docs" / "specs").rglob("*.spec.md"))
    assert specs
    for spec in specs:
        text = spec.read_text(encoding="utf-8")
        link = _design_link(text)
        assert link, f"{spec}: no Design: link"
        design = (spec.parent / link).resolve()
        assert design.is_file(), f"{spec}: Design: {link} does not resolve"
        folder = spec.parent.relative_to(_AKMON / "docs" / "specs")
        assert design.parent.relative_to(_AKMON / "docs" / "design") == folder, f"{spec}: not in its design's folder"
        back = re.findall(r"\]\(([^)#]+\.spec\.md)", design.read_text(encoding="utf-8"))
        assert any((design.parent / target).resolve() == spec for target in back), f"{design}: no link to {spec}"


def test_spec_name_unique(tmp_path: Path) -> None:
    found = _check(_project(tmp_path, specs={"a/x.spec.md": _spec_text(), "b/x.spec.md": _spec_text()}))
    [finding] = _with(found, "name-twice")
    assert "docs/specs/a/x.spec.md" in finding.message
    assert "docs/specs/b/x.spec.md" in finding.message
    assert findings_module.exit_code(found) == 1
    assert _with(_check(_project(tmp_path / "u", specs={"a/x.spec.md": _spec_text()})), "name-twice") == []


# R8 ------------------------------------------------------------------------------------


def _numbered_body(numbers: Iterable[int], athlos: str, marker: str = "") -> str:
    tail = f" · {marker}" if marker else ""
    return "".join(
        f"### R{number}-rule-{number} — Rule {number}{tail} · {athlos}\n\nThe check SHALL do {number}.\n\n"
        f"- **R{number}.1 — case.** Test: `unit {GOOD_TEST}`.\n\n"
        for number in numbers
    )


def _landed_x(athlos: str = "A9.2") -> str:
    return _spec_text(_numbered_body((1, 2, 3), athlos), stage="landed", table=f"| {athlos} the athlos | R1\u2013R3 |")


def _delta_text(body: str, stage: str = "accepted") -> str:
    return f"# Delta — a test\n\n> **Stage: {stage}.** Delta of: [x](x.spec.md).\n\n{body}"


def test_delta_read_with_its_spec(tmp_path: Path) -> None:
    delta = _delta_text(_numbered_body((4,), "A9.1", "ADDED"))
    steps = {"A9.1": ("- [x] R4.1",), "A9.2": ("- [x] R1.1", "- [x] R2.1", "- [x] R3.1")}
    found = _check(
        _project(tmp_path / "a", specs={"x.spec.md": _landed_x(), "x.A9.1.delta.spec.md": delta}, steps=steps)
    )
    assert _errors(found) == []
    assert _with(found, "step-unknown") == []
    # the delta and its specification are one name for a step: a base that also tags A9.1 is no ambiguity
    same = {"x.spec.md": _landed_x("A9.1"), "x.A9.1.delta.spec.md": delta}
    both = {"A9.1": ("- [x] R1.1", "- [x] R2.1", "- [x] R3.1", "- [x] R4.1")}
    assert _errors(_check(_project(tmp_path / "b", specs=same, steps=both))) == []
    missing = _check(_project(tmp_path / "c", specs=same, steps={"A9.1": ("- [x] R1.1", "- [x] R2.1", "- [x] R3.1")}))
    [step] = _with(missing, "step-missing")
    assert "R4.1" in step.message
    assert step.target.startswith("docs/specs/x.A9.1.delta.spec.md")


def test_delta_needs_landed_spec(tmp_path: Path) -> None:
    delta = _delta_text(_numbered_body((4,), "A9.1", "ADDED"))
    alone = _check(_project(tmp_path / "a", specs={"x.A9.1.delta.spec.md": delta}))
    [finding] = _with(alone, "delta-spec-missing")
    assert "docs/specs/x.spec.md" in finding.message
    body = _numbered_body((1, 2, 3), "A9.2", "ADDED (D-X (a))")
    accepted = _spec_text(body, table="| A9.2 the athlos | R1\u2013R3 |")
    unlanded = _check(_project(tmp_path / "b", specs={"x.spec.md": accepted, "x.A9.1.delta.spec.md": delta}))
    [finding] = _with(unlanded, "delta-spec-unlanded")
    assert "docs/specs/x.spec.md" in finding.message
    assert "accepted" in finding.message


def test_delta_numbers_unique(tmp_path: Path) -> None:
    four = _delta_text(_numbered_body((4,), "A9.1", "ADDED"))
    other = _delta_text(_numbered_body((4,), "A9.3", "ADDED"))
    specs = {"x.spec.md": _landed_x(), "x.A9.1.delta.spec.md": four, "x.A9.3.delta.spec.md": other}
    [finding] = _with(_check(_project(tmp_path / "a", specs=specs)), "delta-number")
    assert "docs/specs/x.A9.1.delta.spec.md" in finding.message
    assert "docs/specs/x.A9.3.delta.spec.md" in finding.message
    assert "R5" in finding.fix
    two = _delta_text(_numbered_body((2,), "A9.1", "ADDED"))
    [finding] = _with(
        _check(_project(tmp_path / "b", specs={"x.spec.md": _landed_x(), "x.A9.1.delta.spec.md": two})), "delta-number"
    )
    assert "docs/specs/x.spec.md" in finding.message
    assert "docs/specs/x.A9.1.delta.spec.md" in finding.message
    assert "R4" in finding.fix


def test_delta_order_by_athlos(tmp_path: Path) -> None:
    two = _delta_text(_numbered_body((4,), "A9.2", "ADDED"))
    ten = _delta_text(_numbered_body((4,), "A9.10", "ADDED"))
    specs = {"x.spec.md": _landed_x("A9.3"), "x.A9.2.delta.spec.md": two, "x.A9.10.delta.spec.md": ten}
    [finding] = _with(_check(_project(tmp_path, specs=specs)), "delta-number")
    assert finding.target.startswith("docs/specs/x.A9.10.delta.spec.md")
    assert "holds R4" in finding.message
    assert "higher" not in finding.message


def test_delta_changes_an_existing_number(tmp_path: Path) -> None:
    body = _numbered_body((9,), "A9.1", "MODIFIED (x.spec R9: the rule)") + _numbered_body(
        (2,), "A9.1", "REMOVED (the rule of R2)"
    )
    found = _check(_project(tmp_path, specs={"x.spec.md": _landed_x(), "x.A9.1.delta.spec.md": _delta_text(body)}))
    [finding] = _with(found, "delta-change-unknown")
    assert "R9" in finding.message
    assert "docs/specs/x.spec.md" in finding.message
    assert findings_module.exit_code(found) == 1


def test_delta_never_landed(tmp_path: Path) -> None:
    delta = _delta_text(_numbered_body((4,), "A9.1"), stage="landed")
    found = _check(_project(tmp_path, specs={"x.spec.md": _landed_x(), "x.A9.1.delta.spec.md": delta}))
    [finding] = _with(found, "delta-landed")
    assert "landing deletes" in finding.message + finding.fix
    assert _with(found, "landed-marker") == []


def _main_check(root: Path, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = spec_tool.main(["check", "--root", str(root)])
    return code, capsys.readouterr().out


def test_delta_name_malformed_is_a_finding(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    delta = _delta_text(_numbered_body((4,), "A9.1", "ADDED"))
    for index, name in enumerate(("x.delta.spec.md", "y.a9.delta.spec.md")):
        root = _project(tmp_path / str(index), specs={"x.spec.md": _landed_x(), name: delta})
        code, out = _main_check(root, capsys)
        assert code == 1
        assert "spec.delta-name" in out
        assert name in out
        assert "Traceback" not in out


def test_delta_named_by_athlos(tmp_path: Path) -> None:
    """R8.8: a delta is named by its athlos; a name by an ergon alone is a ``delta-name`` finding with the fix."""
    delta = _delta_text(_numbered_body((4,), "A9.1", "ADDED"))
    wrong = _check(_project(tmp_path / "a", specs={"x.spec.md": _landed_x(), "x.A9.delta.spec.md": delta}))
    [finding] = _with(wrong, "delta-name")
    assert "x.A9.delta.spec.md" in finding.message
    assert "x.A9.1.delta.spec.md" in finding.fix, "the fix names the form with the athlos"
    right = _check(_project(tmp_path / "b", specs={"x.spec.md": _landed_x(), "x.A9.1.delta.spec.md": delta}))
    assert _with(right, "delta-name") == []
    assert _errors(right) == []


def test_delta_stale_fix_names_the_athlos(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    delta = _delta_text(_numbered_body((2,), "A9.1", "MODIFIED (x.spec R2: the rule)"))
    root = _project(tmp_path, specs={"x.spec.md": _landed_x(), "x.A9.1.delta.spec.md": delta})
    code, _ = _main_check(root, capsys)
    assert code == 0
    [finding] = _with(_check(root), "stale")
    assert ".delta.spec.md" not in finding.fix
    assert "A9.1" in finding.fix
    assert "x.spec.md" in finding.fix


def test_proposed_delta_checked_step_fix(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    delta = _delta_text(_numbered_body((4,), "A9.1", "ADDED"), stage="proposed")
    steps = {"A9.1": ("- [x] R4.1",), "A9.2": ("- [x] R1.1", "- [x] R2.1", "- [x] R3.1")}
    root = _project(tmp_path, specs={"x.spec.md": _landed_x(), "x.A9.1.delta.spec.md": delta}, steps=steps)
    code, out = _main_check(root, capsys)
    assert code == 1
    assert "spec.step-unaccepted" in out
    [finding] = _with(_check(root), "step-unaccepted")
    assert ".delta.spec.md" not in finding.fix
    assert "A9.1" in finding.fix
    assert "x.spec.md" in finding.fix


# R9 ------------------------------------------------------------------------------------


def test_ground_required(tmp_path: Path) -> None:
    bare = DEFAULT_BODY.replace("ADDED (D-X (a))", "ADDED")
    found = _check(_project(tmp_path / "a", specs={"x.spec.md": _spec_text(bare)}))
    [finding] = _with(found, "ground-missing")
    assert "R1" in finding.message
    assert "ADDED (<decision>)" in finding.fix
    delta = _delta_text(_numbered_body((4,), "A9.1", "ADDED"))
    in_delta = _check(_project(tmp_path / "b", specs={"x.spec.md": _landed_x(), "x.A9.1.delta.spec.md": delta}))
    assert _with(in_delta, "ground-missing") == []
    assert _with(_check(_project(tmp_path / "c")), "ground-missing") == []
    off = _project(
        tmp_path / "d", specs={"x.spec.md": _spec_text(bare)}, files={RECORD: "[spec]\nrequire_ground = false\n"}
    )
    assert _with(_check(off), "ground-missing") == []


def test_ground_off_warns(tmp_path: Path) -> None:
    bare = DEFAULT_BODY.replace("ADDED (D-X (a))", "ADDED")
    off = _project(tmp_path, specs={"x.spec.md": _spec_text(bare)}, files={RECORD: "[spec]\nrequire_ground = false\n"})
    found = _check(off)
    assert findings_module.exit_code(found) == 0
    warned = [item for item in found if item.severity == "warn" and "R1" in item.message]
    assert len(warned) == 1
    assert "ADDED (<decision>)" in warned[0].fix


def test_show_test(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    body = DEFAULT_BODY.replace("ADDED (D-X (a))", "ADDED (ADR 0034/D17)")
    text = _spec_text(body).replace("Design: none.", "Design: [x](../design/x.md).")
    root = _project(tmp_path, specs={"x.spec.md": text})
    assert spec_tool.main(["show", "--root", str(root), "--test", GOOD_TEST]) == 0
    out = capsys.readouterr().out
    for piece in ("x#R1.1", "first", "One", "ADR 0034/D17", "A9.1", "docs/design/x.md", "docs/specs/x.spec.md"):
        assert piece in out
    assert spec_tool.main(["show", "--root", str(root), "--test", f"{TEST_FILE}::test_other"]) == 1
    assert "no scenario names" in capsys.readouterr().out


def _class_test_project(root: Path, reference: str) -> Path:
    body = DEFAULT_BODY.replace(f"unit {GOOD_TEST}", f"unit {reference}")
    return _project(root, specs={"x.spec.md": _spec_text(body)})


def test_show_test_pytest_ids(tmp_path: Path) -> None:
    plain = _class_test_project(tmp_path / "a", GOOD_TEST)
    assert spec_tool.show_test(plain, f"{GOOD_TEST}[case-1]", TEXTS)
    assert spec_tool.show_test(plain, f"{TEST_FILE}::TestX::test_a", TEXTS)
    held = _class_test_project(tmp_path / "b", f"{TEST_FILE}::TestA::test_a")
    assert spec_tool.show_test(held, f"{TEST_FILE}::TestA::test_a[x]", TEXTS)
    assert spec_tool.show_test(held, f"{TEST_FILE}::TestB::test_a", TEXTS) == []
    assert spec_tool.show_test(held, GOOD_TEST, TEXTS) == []


def test_show_test_absolute_hint(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _project(tmp_path)
    assert spec_tool.main(["show", "--root", str(root), "--test", f"{root / TEST_FILE}::test_a"]) == 2
    out = capsys.readouterr().out
    assert f"write the path from the project root: {GOOD_TEST}" in out
    assert spec_tool.main(["show", "--root", str(root), "--test", "/nowhere/y.py::test_b"]) == 2
    assert "<" not in capsys.readouterr().out


def test_show_test_delta_design(tmp_path: Path) -> None:
    base = _landed_x().replace("Design: none.", "Design: [x](../design/x.md).")
    delta = _delta_text(_numbered_body((4,), "A9.1", "ADDED"))
    root = _project(tmp_path, specs={"x.spec.md": base, "x.A9.1.delta.spec.md": delta})
    shown = [line for line in spec_tool.show_test(root, GOOD_TEST, TEXTS) if "design:" in line]
    assert shown
    assert all(line.endswith("docs/design/x.md") for line in shown)


def test_design_link_keeps_table() -> None:
    text = (
        "# S\n\n| Athlos | Requirements |\n|---|---|\n| A9.1 the athlos, Design: [x](../d.md) | R1 |\n\n" + DEFAULT_BODY
    )
    spec = spec_tool.parse_spec("docs/specs/x.spec.md", text)
    assert spec.design == "../d.md"
    assert [row.athlos for row in spec.table] == ["A9.1"]


# the command line ---------------------------------------------------------------------


def test_main_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert spec_tool.main(["check", "--root", str(_project(tmp_path / "ok"))]) == 0
    assert "OK spec.summary" in capsys.readouterr().out
    bad = _project(tmp_path / "bad", specs={"a.spec.md": _spec_text(table=None)})
    assert spec_tool.main(["check", "--root", str(bad)]) == 1
    assert "ERROR spec.table-missing" in capsys.readouterr().out
    broken = _project(tmp_path / "broken", files={RECORD: "[spec]\npaths = 3\n"})
    assert spec_tool.main(["check", "--root", str(broken)]) == 2
    assert capsys.readouterr().out.startswith("error: ")


@pytest.mark.parametrize(
    ("glob", "why"),
    [('""', "it is empty"), ('"/abs/*.md"', "it is absolute"), ('"../x/*.md"', "it holds a .. component")],
)
def test_unusable_globs_are_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str], glob: str, why: str) -> None:
    root = _project(tmp_path, files={RECORD: f"[spec]\npaths = [{glob}]\n"})
    assert spec_tool.main(["check", "--root", str(root)]) == 2
    assert why in capsys.readouterr().out


# show (A89.2, R6.5) ----------------------------------------------------------------------


def test_show_states(tmp_path: Path) -> None:
    """Checked with its test is done, checked without it is failing with the reason, unchecked is open."""
    body = DEFAULT_BODY + (
        "- **R1.2 — second.** GIVEN a · WHEN b · THEN c. Test: `unit tests/test_x.py::test_missing`.\n"
        f"- **R1.3 — third.** GIVEN a · WHEN b · THEN c. Test: `unit {GOOD_TEST}`.\n"
    )
    steps = {"A9.1": ("- [x] R1.1", "- [x] R1.2", "- [ ] R1.3", "- [ ] write it")}
    root = _project(tmp_path, specs={"a.spec.md": _spec_text(body)}, steps=steps)
    states = spec_tool.show(root, TEXTS, "A9.1")
    assert [(item.step, item.state) for item in states] == [
        ("R1.1", "done"),
        ("R1.2", "failing"),
        ("R1.3", "open"),
        ("write it", "open"),
    ]
    assert "test_missing" in states[1].reason
    assert spec_tool.show_lines(states, "A9.1", TEXTS)[-1] == "A9.1: 1 done, 1 failing, 2 open"


def test_show_unknown_athlos(tmp_path: Path) -> None:
    root = _project(tmp_path, steps={"A9.1": ("- [ ] R1.1",)})
    with pytest.raises(spec_tool.SpecError, match=r"A9\.7"):
        spec_tool.show(root, TEXTS, "A9.7")


# land (A89.2, R6.6 and R8.7) ---------------------------------------------------------------------

LAND_SPEC = """# Specification — a land test

> **Stage: accepted.** Design: [the design](../design/x.md).

### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The check SHALL do one.

- **R1.1 — first.** GIVEN a · WHEN b · THEN c. Test: `unit tests/test_x.py::test_a`.

### R2-rule-2 — Two · MODIFIED (other.spec R5: the old sentence) · A9.2

The check SHALL do two.

- **R2.1 — second.** GIVEN a · WHEN b · THEN c. Test: `unit tests/test_x.py::test_a`.

### R3-rule-3 — Three · REMOVED (the old rule) · A9.1

The check SHALL NOT do three.

- **R3.1 — third.** GIVEN a · WHEN b · THEN c. Test: `unit tests/test_x.py::test_a`.

| Athlos | Requirements |
|---|---|
| A9.1 the first athlos | R1, R3 |
| A9.2 the second athlos | R2 |
"""


def _land_project(root: Path, files: dict[str, str] | None = None, *, done: tuple[str, ...] = ("A9.1", "A9.2")) -> Path:
    """A project whose specifications live in ``specs/``, an ergon with the athloses ``A9.1`` and ``A9.2``, and git."""
    _write(root, RECORD, '[spec]\npaths = ["specs/**/*.spec.md"]\n')
    _write(root, "specs/x.spec.md", LAND_SPEC)
    _write(root, TEST_FILE, "def test_a():\n    pass\n")
    ergon = "_aitna/.ergon/A9-demo"
    _write(root, f"{ergon}/PLAN.md", _plan_text(("A9.1", "A9.2")))
    first = ("- [x] R1.1", "- [x] R3.1") if "A9.1" in done else ("- [x] R1.1", "- [ ] R3.1")
    second = ("- [x] R2.1",) if "A9.2" in done else ("- [ ] R2.1",)
    _write(root, f"{ergon}/1/ATHLOS.md", _athlos_text(first))
    _write(root, f"{ergon}/2/ATHLOS.md", _athlos_text(second))
    for name, text in (files or {}).items():
        _write(root, name, text)
    for command in (
        ["init", "-q"],
        ["add", "-A"],
        ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base"],
    ):
        subprocess.run(["git", *command], cwd=root, check=True, capture_output=True)
    return root


def _commits(root: Path) -> str:
    return subprocess.run(
        ["git", "rev-list", "--count", "HEAD"], cwd=root, check=True, capture_output=True, text=True
    ).stdout.strip()


def test_land_preview_and_apply(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _land_project(tmp_path)
    before = (root / "specs/x.spec.md").read_text(encoding="utf-8")
    assert spec_tool.main(["land", "A9.1", "--root", str(root)]) == 0
    preview = capsys.readouterr().out
    assert "R1" in preview and "R3" in preview, "the markers tagged A9.1 are previewed"
    assert "R2: " not in preview, "the markers tagged A9.2 are not resolved"
    assert "markers left: R2" in preview, "the stage stays while A9.2's marker is left"
    assert "design/x.md" in preview, "the design to follow is named"
    assert (root / "specs/x.spec.md").read_text(encoding="utf-8") == before, "a preview writes nothing"

    assert spec_tool.main(["land", "A9.1", "--apply", "--root", str(root)]) == 0
    applied = capsys.readouterr().out
    assert "git commit" in applied and "A9.1" in applied, "it prints the commit to make"
    text = (root / "specs/x.spec.md").read_text(encoding="utf-8")
    assert "### R1-rule-1 — One · ground D-X (a) · A9.1" in text and "ADDED" not in text
    assert "R3" not in text.split("| Athlos")[0], "the removed requirement and its scenario leave the file"
    assert "MODIFIED (other.spec R5: the old sentence)" in text, "the other athlos's marker stays"
    assert "Stage: accepted" in text, "the stage stays while a marker is left"
    assert _commits(root) == "1", "landing commits nothing"
    assert _errors(_check(root)) == [], "the whole check is clean after a landing, the removed requirement's steps gone"

    assert spec_tool.main(["land", "A9.2", "--apply", "--root", str(root)]) == 0
    assert "Stage: landed" in (root / "specs/x.spec.md").read_text(encoding="utf-8"), "the last marker sets landed"
    assert _errors(_check(root)) == []
    assert _commits(root) == "1"


def test_land_refuses_an_athlos_that_is_not_done(tmp_path: Path) -> None:
    root = _land_project(tmp_path, done=("A9.2",))
    spec_tool.plan_landing(root, TEXTS, "A9.1")  # previewing is allowed
    with pytest.raises(spec_tool.SpecError, match=r"R3\.1"):
        spec_tool.apply_landing(root, TEXTS, "A9.1")


DELTA = """# Delta — a land test

> **Stage: accepted.** Delta of: [x](x.spec.md).

### R4-rule-4 — Four · ADDED · A9.3

The check SHALL do four.

- **R4.1 — fourth.** GIVEN a · WHEN b · THEN c. Test: `unit tests/test_x.py::test_a`.

| Athlos | Requirements |
|---|---|
| A9.3 the delta athlos | R4 |
"""


def test_land_merges_delta(tmp_path: Path) -> None:
    landed = LAND_SPEC.replace("accepted", "landed")
    for marker in (" ADDED (D-X (a)) ·", " MODIFIED (other.spec R5: the old sentence) ·", " REMOVED (the old rule) ·"):
        landed = landed.replace(marker, "")
    root = _land_project(tmp_path)
    _write(root, "specs/x.spec.md", landed)
    _write(root, "specs/x.A9.3.delta.spec.md", DELTA)
    ergon = "_aitna/.ergon/A9-demo"
    _write(root, f"{ergon}/PLAN.md", _plan_text(("A9.1", "A9.2", "A9.3")))
    _write(root, f"{ergon}/3/ATHLOS.md", _athlos_text(("- [x] R4.1",)))
    subprocess.run(["git", "add", "-A"], cwd=root, check=True, capture_output=True)
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "delta"],
        cwd=root,
        check=True,
        capture_output=True,
    )
    spec_tool.apply_landing(root, TEXTS, "A9.3")
    merged = spec_tool.parse_spec("x.spec.md", (root / "specs/x.spec.md").read_text(encoding="utf-8"))
    assert [item.number for item in merged.requirements] == [1, 2, 3, 4], "R4 takes its place in number order"
    assert merged.requirements[3].marker == "", "its marker is resolved"
    assert merged.stage == "landed"
    assert not (root / "specs/x.A9.3.delta.spec.md").exists(), "the delta file is deleted"
    assert _commits(root) == "2", "nothing is committed"
    assert {row.athlos for row in merged.table} == {"A9.1", "A9.2", "A9.3"}, "the table follows the tags"


def _steps_of(root: Path, number: int) -> list[str]:
    path = root / "_aitna/.ergon/A9-demo" / str(number) / "ATHLOS.md"
    return [line for line in path.read_text(encoding="utf-8").split("\n") if line.startswith("- [")]


def _table_of(root: Path) -> list[str]:
    text = (root / "specs/x.spec.md").read_text(encoding="utf-8")
    return [line for line in text.split("\n") if line.startswith("| A9.")]


def test_land_rewrites_only_the_rows_that_differ(tmp_path: Path) -> None:
    """A row whose requirements already equal the derived ones stays byte-identical, however it is written."""
    extra = "".join(
        f"### R{n}-rule-{n} — N{n} · A9.3\n\nThe check SHALL do {n}.\n\n"
        f"- **R{n}.1 — s.** GIVEN a · WHEN b · THEN c. Test: `unit {GOOD_TEST}`.\n\n"
        for n in (4, 5, 6)
    )
    text = LAND_SPEC.replace("| Athlos | Requirements |", extra + "| Athlos | Requirements |")
    text = text.rstrip("\n") + "\n| A9.3 the third  athlos | R4, R5, R6 |\n"
    root = _land_project(tmp_path, {"specs/x.spec.md": text})
    before = _table_of(root)
    spec_tool.apply_landing(root, TEXTS, "A9.1")
    after = _table_of(root)
    assert after[0] == "| A9.1 the first athlos | R1 |", "the row whose requirements changed is rewritten"
    assert after[1:] == before[1:], "every other row is byte-identical"


def test_land_appends_a_row_for_a_new_athlos_and_keeps_the_others(tmp_path: Path) -> None:
    landed = LAND_SPEC.replace("accepted", "landed")
    for marker in (" ADDED (D-X (a)) ·", " MODIFIED (other.spec R5: the old sentence) ·", " REMOVED (the old rule) ·"):
        landed = landed.replace(marker, "")
    landed = landed.replace("| A9.1 the first athlos | R1, R3 |", "| A9.1  the first athlos | R1, R3 |")
    root = _land_project(tmp_path, {"specs/x.spec.md": landed, "specs/x.A9.3.delta.spec.md": DELTA})
    ergon = "_aitna/.ergon/A9-demo"
    _write(root, f"{ergon}/PLAN.md", _plan_text(("A9.1", "A9.2", "A9.3")))
    _write(root, f"{ergon}/3/ATHLOS.md", _athlos_text(("- [x] R4.1",)))
    spec_tool.apply_landing(root, TEXTS, "A9.3")
    rows = _table_of(root)
    assert rows[0] == "| A9.1  the first athlos | R1, R3 |", "an untouched row keeps its bytes"
    assert rows[-1] == "| A9.3 the delta athlos | R4 |", "a new athlos gets a row"


SHARED_SPEC = """# Specification — a shared requirement

> **Stage: accepted.** Design: [the design](../design/x.md).

### R1-rule-1 — One · ADDED · A9.1, A9.2

The check SHALL do one.

- **R1.1 — first.** GIVEN a · WHEN b · THEN c. Test: `unit tests/test_x.py::test_a`.
- **R1.2 — second.** GIVEN a · WHEN b · THEN c. Test: `unit tests/test_x.py::test_a`. · A9.2

| Athlos | Requirements |
|---|---|
| A9.1 the first athlos | R1 |
| A9.2 the second athlos | R1 |
"""


def test_land_shared_requirement_waits(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """R6.11: a requirement several athloses share lands with the last of them."""
    root = _land_project(tmp_path, {"specs/x.spec.md": SHARED_SPEC})
    ergon = "_aitna/.ergon/A9-demo"
    _write(root, f"{ergon}/1/ATHLOS.md", _athlos_text(("- [x] R1.1",)))
    _write(root, f"{ergon}/2/ATHLOS.md", _athlos_text(("- [ ] R1.2",)))
    assert spec_tool.main(["land", "A9.1", "--apply", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "R1 waits for A9.2" in out
    text = (root / "specs/x.spec.md").read_text(encoding="utf-8")
    assert "### R1-rule-1 — One · ADDED · A9.1, A9.2" in text, "the marker stays"
    assert "Stage: accepted" in text, "the stage is not landed"

    _write(root, f"{ergon}/2/ATHLOS.md", _athlos_text(("- [x] R1.2",)))
    assert spec_tool.main(["land", "A9.2", "--apply", "--root", str(root)]) == 0
    text = (root / "specs/x.spec.md").read_text(encoding="utf-8")
    assert "### R1-rule-1 — One · A9.1, A9.2" in text and "ADDED" not in text, "the last athlos resolves it"
    assert "Stage: landed" in text


def test_land_counts_the_athlos_of_a_scenario_tag(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """R6.11: a requirement is an athlos's own through its scenarios' tags too, not only through its heading."""
    tagged = SHARED_SPEC.replace("ADDED · A9.1, A9.2", "ADDED · A9.1")
    root = _land_project(tmp_path, {"specs/x.spec.md": tagged})
    ergon = "_aitna/.ergon/A9-demo"
    _write(root, f"{ergon}/1/ATHLOS.md", _athlos_text(("- [x] R1.1",)))
    _write(root, f"{ergon}/2/ATHLOS.md", _athlos_text(("- [ ] R1.2",)))
    assert spec_tool.main(["land", "A9.1", "--apply", "--root", str(root)]) == 0
    assert "R1 waits for A9.2" in capsys.readouterr().out
    file = root / "specs/x.spec.md"
    assert "### R1-rule-1 — One · ADDED · A9.1" in file.read_text(encoding="utf-8"), "the marker stays"

    _write(root, f"{ergon}/2/ATHLOS.md", _athlos_text(("- [x] R1.2",)))
    assert spec_tool.main(["land", "A9.2", "--apply", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "nothing to land" not in out
    text = file.read_text(encoding="utf-8")
    assert "### R1-rule-1 — One · A9.1" in text and "ADDED" not in text, "the scenario's athlos resolves the marker"
    assert "Stage: landed" in text


DELTA_REMOVING = """# Delta — a removal

> **Stage: accepted.** Delta of: [x](x.spec.md).

### R3-rule-3 — Three · REMOVED (the old rule) · A9.3

The check SHALL NOT do three.

- **R3.1 — the absence.** GIVEN a · WHEN b · THEN c. Test: `unit tests/test_x.py::test_a`.

| Athlos | Requirements |
|---|---|
| A9.3 the delta athlos | R3 |
"""


def _landed_spec() -> str:
    landed = LAND_SPEC.replace("accepted", "landed")
    for marker in (" ADDED (D-X (a)) ·", " MODIFIED (other.spec R5: the old sentence) ·", " REMOVED (the old rule) ·"):
        landed = landed.replace(marker, "")
    return landed


def test_land_removed_drops_steps(tmp_path: Path) -> None:
    """R6.12: a removed requirement leaves with its steps, and the check reports nothing."""
    root = _land_project(tmp_path, {"specs/x.spec.md": _landed_spec(), "specs/x.A9.3.delta.spec.md": DELTA_REMOVING})
    ergon = "_aitna/.ergon/A9-demo"
    _write(root, f"{ergon}/PLAN.md", _plan_text(("A9.1", "A9.2", "A9.3")))
    _write(root, f"{ergon}/3/ATHLOS.md", _athlos_text(("- [x] R3.1", "- [x] write the doc")))
    spec_tool.apply_landing(root, TEXTS, "A9.3")
    merged = spec_tool.parse_spec("x.spec.md", (root / "specs/x.spec.md").read_text(encoding="utf-8"))
    assert [item.number for item in merged.requirements] == [1, 2], "R3 is gone"
    assert _steps_of(root, 3) == ["- [x] write the doc"], "its step R3.1 is gone, the free-text step stays"
    assert _steps_of(root, 1) == ["- [x] R1.1"], "the step of the old R3 in A9.1's file goes with it"
    assert _errors(_check(root)) == []


def test_land_removes_only_the_dropped_step_lines(tmp_path: Path) -> None:
    """R6.12: the athlos file keeps every byte but the dropped step lines, a section of its own included."""
    root = _land_project(tmp_path)
    path = root / "_aitna/.ergon/A9-demo/1/ATHLOS.md"
    original = (
        _athlos_text(("- [x] R1.1", "- [x] R3.1")) + "\n## Notes\n\nA note that is not a step: R3.1 stays here.\n"
    )
    path.write_text(original, encoding="utf-8")
    spec_tool.apply_landing(root, TEXTS, "A9.1")
    assert path.read_text(encoding="utf-8") == original.replace("- [x] R3.1\n", "", 1)


def test_land_writes_through_one_atomic_write(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The specifications and athlos files go through park's ``write_files``; the deltas leave only after it."""
    root = _land_project(tmp_path, {"specs/x.spec.md": _landed_spec(), "specs/x.A9.3.delta.spec.md": DELTA_REMOVING})
    ergon = "_aitna/.ergon/A9-demo"
    _write(root, f"{ergon}/PLAN.md", _plan_text(("A9.1", "A9.2", "A9.3")))
    _write(root, f"{ergon}/3/ATHLOS.md", _athlos_text(("- [x] R3.1",)))
    before = (root / "specs/x.spec.md").read_text(encoding="utf-8")
    written: list[list[Path]] = []

    def refuse(files: list[tuple[Path, str]]) -> None:
        written.append([path for path, _ in files])
        raise OSError("disk full")

    monkeypatch.setattr(spec_tool.park, "write_files", refuse)
    with pytest.raises(OSError, match="disk full"):
        spec_tool.apply_landing(root, TEXTS, "A9.3")
    assert [path.name for path in written[0]] == ["x.spec.md", "ATHLOS.md", "ATHLOS.md"]
    assert (root / "specs/x.spec.md").read_text(encoding="utf-8") == before, "a failed write leaves the file"
    assert (root / "specs/x.A9.3.delta.spec.md").exists(), "the delta stays when the write failed"


def test_land_keeps_a_heading_that_is_not_a_requirement(tmp_path: Path) -> None:
    """A requirement block closes on any heading, so a removed block does not take the section after it."""
    notes = "### Notes\n\nA note that outlives R3.\n\n"
    text = LAND_SPEC.replace("| Athlos | Requirements |", notes + "| Athlos | Requirements |")
    root = _land_project(tmp_path, {"specs/x.spec.md": text})
    spec_tool.apply_landing(root, TEXTS, "A9.1")
    after = (root / "specs/x.spec.md").read_text(encoding="utf-8")
    assert "A note that outlives R3." in after and "### Notes" in after


def test_land_delta_modified_and_removed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A delta's MODIFIED replaces the requirement in its place and its REMOVED deletes it, with the follow lines."""
    delta = """# Delta — change and remove

> **Stage: accepted.** Delta of: [x](x.spec.md).

### R2-rule-2 — Two changed · MODIFIED (other.spec R5: the old sentence) · A9.3

The check SHALL do two differently.

- **R2.1 — second.** GIVEN a · WHEN b · THEN c. Test: `unit tests/test_x.py::test_a`.

### R3-rule-3 — Three · REMOVED (the old rule) · A9.3

The check SHALL NOT do three.

- **R3.1 — the absence.** GIVEN a · WHEN b · THEN c. Test: `unit tests/test_x.py::test_a`.

| Athlos | Requirements |
|---|---|
| A9.3 the delta athlos | R2, R3 |
"""
    root = _land_project(tmp_path, {"specs/x.spec.md": _landed_spec(), "specs/x.A9.3.delta.spec.md": delta})
    ergon = "_aitna/.ergon/A9-demo"
    _write(root, f"{ergon}/PLAN.md", _plan_text(("A9.1", "A9.2", "A9.3")))
    _write(root, f"{ergon}/2/ATHLOS.md", _athlos_text(("- [x] a free step",)))  # R2 passes to A9.3
    _write(root, f"{ergon}/3/ATHLOS.md", _athlos_text(("- [x] R2.1", "- [x] R3.1")))
    assert spec_tool.main(["land", "A9.3", "--apply", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert "R2: MODIFIED" in out and "R3: REMOVED" in out
    assert "change this at its owner — other.spec R5: the old sentence" in out
    assert "change this at its owner — the old rule" in out
    merged = (root / "specs/x.spec.md").read_text(encoding="utf-8")
    assert "The check SHALL do two differently." in merged and "The check SHALL do two.\n" not in merged
    assert "### R3" not in merged
    assert not (root / "specs/x.A9.3.delta.spec.md").exists()
    assert _errors(_check(root)) == []


def test_land_modified_in_the_same_specification_has_no_follow_line(tmp_path: Path) -> None:
    """A MODIFIED whose statement is this specification's own is changed in the file: nothing to change elsewhere."""
    text = LAND_SPEC.replace("(other.spec R5: the old sentence)", "(x.spec R2: the old sentence)")
    root = _land_project(tmp_path, {"specs/x.spec.md": text})
    landing = spec_tool.plan_landing(root, TEXTS, "A9.2")
    assert not [line for line in landing.lines if "change this at its owner" in line]
    other = spec_tool.plan_landing(_land_project(tmp_path / "other"), TEXTS, "A9.2")
    assert [line for line in other.lines if "change this at its owner" in line], "another specification's is named"


# the ground survives landing (A89.4, R14) -----------------------------------------------------

GROUND = "ADR 0034/D17"


def test_land_keeps_ground(tmp_path: Path) -> None:
    """R14.1: landing turns ``ADDED (<decision>)`` into ``ground <decision>`` and drops nothing else."""
    root = _land_project(tmp_path, {"specs/x.spec.md": LAND_SPEC.replace("ADDED (D-X (a))", f"ADDED ({GROUND})")})
    spec_tool.apply_landing(root, TEXTS, "A9.1")
    text = (root / "specs/x.spec.md").read_text(encoding="utf-8")
    assert f"### R1-rule-1 — One · ground {GROUND} · A9.1\n" in text
    assert "ADDED" not in text
    assert _errors(_check(root)) == [], "the landed line is no marker for the check"


def test_landed_ground_is_no_marker(tmp_path: Path) -> None:
    """R14.2: a landed specification with a ground passes, and the parser reads the ground."""
    body = _LANDED_BODY.replace("One · A9.1", f"One · ground {GROUND} · A9.1")
    found = _check(_project(tmp_path, specs={"a.spec.md": _spec_text(body, stage="landed")}))
    assert _with(found, "landed-marker") == []
    assert _errors(found) == []
    [requirement] = spec_tool.parse_spec("a.spec.md", body).requirements
    assert (requirement.marker, requirement.ground, requirement.groups) == ("", GROUND, (("A9.1",),))
    assert requirement.title == "One"


# the drift of landed tests (A89.4, R12) ------------------------------------------------------

DRIFT_SPEC = """# Specification — drift

> **Stage: accepted.** Design: none.

### R2-rule-2 — Two{marker} · A9.1

The check SHALL do two.

- **R2.1 — second.** GIVEN a · WHEN b · THEN c. Test: `unit tests/test_x.py::test_a`.

| Athlos | Requirements |
|---|---|
| A9.1 the athlos | R2 |
"""
DRIFT_TESTS = "def test_a():\n    assert 1\n\n\ndef test_b():\n    assert 2\n"


def _git_in(root: Path, *args: str) -> str:
    command = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *args]
    return subprocess.run(command, cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def _drift_project(root: Path, *, branch: str = "_aitna/A9-demo.1", tests: str = DRIFT_TESTS) -> Path:
    """A repository whose first commit holds a landed ``R2`` naming ``test_a``; the job branch is checked out."""
    _write(root, RECORD, "")
    _write(root, "docs/specs/x.spec.md", DRIFT_SPEC.format(marker=""))
    _write(root, TEST_FILE, tests)
    _git_in(root, "init", "-q", "-b", "main")
    _git_in(root, "add", "-A")
    _git_in(root, "commit", "-q", "-m", "base")
    _git_in(root, "checkout", "-q", "-b", branch)
    return root


def _drift_check(root: Path, capsys: pytest.CaptureFixture[str], *extra: str) -> tuple[int, str]:
    code = spec_tool.main(["check", "--root", str(root), "--base", "main", *extra])
    return code, capsys.readouterr().out


def _change_test_a(root: Path) -> None:
    _write(root, TEST_FILE, DRIFT_TESTS.replace("assert 1", "assert 1 + 0"))


def test_drift_without_marker(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """R12.1: a landed requirement's test changed since the base, with no marker under the branch's athlos, fails."""
    root = _drift_project(tmp_path)
    assert _drift_check(root, capsys)[0] == 0, "nothing changed, nothing drifts"
    _change_test_a(root)
    code, out = _drift_check(root, capsys)
    assert code == 1
    [line] = [line for line in out.split("\n") if "spec.drift" in line]
    assert "R2" in line and f"{TEST_FILE}::test_a" in line
    assert "MODIFIED" in line and "A9.1" in line, "the fix names the marker and the athlos"
    _write(root, TEST_FILE, "")  # a deleted test is drift too
    assert "spec.drift" in _drift_check(root, capsys)[1]


def test_drift_with_marker(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """R12.2: the same change under ``R2 · MODIFIED (...) · A9.1`` passes; a marker under another athlos does not."""
    root = _drift_project(tmp_path)
    _change_test_a(root)
    marked = DRIFT_SPEC.format(marker=" · MODIFIED (the old rule)")
    _write(root, "docs/specs/x.spec.md", marked)
    code, out = _drift_check(root, capsys)
    assert (code, "spec.drift" in out) == (0, False), out
    _write(root, "docs/specs/x.spec.md", marked.replace("· A9.1", "· A9.2").replace("| A9.1 the", "| A9.2 the"))
    assert "spec.drift" in _drift_check(root, capsys)[1], "a marker of another athlos is no excuse"


def test_drift_function_scoped(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """R12.3: an edit to a neighbour in the same file is not drift; ``--base`` alone reads the merge base."""
    root = _drift_project(tmp_path)
    _write(root, TEST_FILE, DRIFT_TESTS.replace("assert 2", "assert 2 + 0"))
    code, out = _drift_check(root, capsys)
    assert (code, "spec.drift" in out) == (0, False), out
    assert spec_tool.main(["check", "--root", str(root), "--base"]) == 0, "the default base is the merge base"
    capsys.readouterr()


SHAPED_TESTS = '''import pytest


@pytest.mark.parametrize(
    "value",
    [1, 2],
)
def test_a(
    value,
):
    text = """
first
"""
    assert value


def test_b():
    assert 2
'''


@pytest.mark.parametrize(
    ("before", "after", "verdict"),
    [
        ("[1, 2]", "[1, 2, 3]", "drift"),
        ("assert value", "assert value or True", "drift"),
        ("first", "second", "drift"),
        ("assert 2", "assert 2 + 0", "none"),
    ],
)
def test_drift_reads_a_python_function_as_ast_does(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], before: str, after: str, verdict: str
) -> None:
    """A decorator over several lines, a signature closed at column 0 and a string at column 0 belong to the function.

    The twin reads the same function without ``ast``; this pins the answer both give.
    """
    root = _drift_project(tmp_path, tests=SHAPED_TESTS)
    _write(root, TEST_FILE, SHAPED_TESTS.replace(before, after))
    assert ("drift" if "spec.drift" in _drift_check(root, capsys)[1] else "none") == verdict


# the ground's stage (A89.4, R13) ----------------------------------------------------------------

ADR_PARTIAL = "# 0099 — a decision\n\n- **Status:** Accepted for **D01**. The owner answered in session.\n"
ADR_ALL = "# 0098 — another\n\n- **Status:** Accepted\n"
ADR_PROPOSED = "# 0097 — a third\n\n- **Status:** Proposed\n"


def _grounded(ground: str, stage: str = "accepted") -> dict[str, str]:
    body = DEFAULT_BODY.replace("ADDED (D-X (a))", f"ADDED ({ground})")
    return {"a.spec.md": _spec_text(body, stage=stage)}


def test_ground_block_accepted(tmp_path: Path) -> None:
    """R13.1: a ground on an ADR block the status does not accept fails an accepted specification, naming the block."""
    adrs = {"docs/adr/0099-x.md": ADR_PARTIAL, "docs/adr/0098-y.md": ADR_ALL, "docs/adr/0097-z.md": ADR_PROPOSED}
    found = _check(_project(tmp_path / "a", specs=_grounded("ADR 0099/D02"), files=adrs))
    [finding] = _with(found, "ground-block")
    assert "ADR 0099/D02" in finding.message and "R1" in finding.message
    assert "docs/adr/0099-x.md" in finding.fix
    assert findings_module.exit_code(found) == 1
    for index, ground in enumerate(("ADR 0099/D01", "ADR 0098/D07", "D-X (a)")):
        accepted = _check(_project(tmp_path / f"ok{index}", specs=_grounded(ground), files=adrs))
        assert _with(accepted, "ground-block") == [], ground
    for index, ground in enumerate(("ADR 0097/D01", "ADR 0096/D01")):
        refused = _check(_project(tmp_path / f"no{index}", specs=_grounded(ground), files=adrs))
        assert len(_with(refused, "ground-block")) == 1, ground
    landed = _check(
        _project(
            tmp_path / "landed",
            specs={
                "a.spec.md": _spec_text(
                    _LANDED_BODY.replace("One · A9.1", "One · ground ADR 0099/D02 · A9.1"), stage="landed"
                )
            },
            files=adrs,
        )
    )
    assert len(_with(landed, "ground-block")) == 1, "a landed specification keeps its ground's stage too"


def test_ground_block_proposed_spec(tmp_path: Path) -> None:
    """R13.2: under ``proposed`` the same ground passes; a project with no ADR folder is not asked."""
    adrs = {"docs/adr/0099-x.md": ADR_PARTIAL}
    found = _check(_project(tmp_path / "a", specs=_grounded("ADR 0099/D02", stage="proposed"), files=adrs))
    assert _with(found, "ground-block") == []
    bare = _check(_project(tmp_path / "b", specs=_grounded("ADR 0099/D02")))
    assert _with(bare, "ground-block") == [], "no docs/adr folder, no ADR to read"


# leftovers of the A89.2 review (A89.4) ---------------------------------------------------------


def test_show_ambiguous_says_several_specifications(tmp_path: Path) -> None:
    """``show`` says "several specifications" for a bare id that more than two specifications tag, as the check does."""
    specs = {"a.spec.md": _spec_text(), "b.spec.md": _spec_text(), "c.spec.md": _spec_text()}
    root = _project(tmp_path, specs=specs, steps={"A9.1": ("- [ ] R1.1",)})
    [state] = spec_tool.show(root, TEXTS, "A9.1")
    assert state.state == "failing"
    assert "several specifications" in state.reason
    assert "a.spec#R1.1" in state.reason and "c.spec#R1.1" in state.reason


def test_athlos_key_compares_the_task_number_as_a_number() -> None:
    """``A9`` sorts before ``A10``: the table's first row and a shared requirement's waits follow it."""
    ordered = sorted(["A10.1", "A9.10", "A9.2", "A9.1", "A100.1"], key=spec_tool._athlos_key)
    assert ordered == ["A9.1", "A9.2", "A9.10", "A10.1", "A100.1"]


def test_table_missing_names_the_first_athlos_by_number(tmp_path: Path) -> None:
    body = DEFAULT_BODY.replace("· A9.1", "· A10.1") + f"- **R1.2 — second.** Test: `unit {GOOD_TEST}`. · A9.1\n"
    found = _check(_project(tmp_path, specs={"a.spec.md": _spec_text(body, table=None)}))
    [finding] = _with(found, "table-missing")
    assert "A9.1" in finding.fix and "A10.1" not in finding.fix


def test_show_test_nested_parameter_id(tmp_path: Path) -> None:
    """A pytest parameter id that holds brackets (``test_a[x[1]]``) is stripped whole."""
    root = _class_test_project(tmp_path, GOOD_TEST)
    assert spec_tool.show_test(root, f"{GOOD_TEST}[x[1]]", TEXTS)
    assert spec_tool.show_test(root, f"{GOOD_TEST}[a-[b]-c]", TEXTS)


def test_land_with_test_option_is_unrecognized(capsys: pytest.CaptureFixture[str]) -> None:
    """``land A9.1 --test x`` names ``--test x`` as the stray argument, not the athlos (the twin says the same)."""
    with pytest.raises(SystemExit) as stopped:
        spec_tool.main(["land", "A9.1", "--test", "x"])
    assert stopped.value.code == 2
    assert "unrecognized arguments: --test x" in capsys.readouterr().err


# the leaf module (A89.2 fixes: no import cycle between park and spec) -------------------------


def test_park_imports_the_leaf_and_spec_re_exports_it() -> None:
    """``park`` reaches the specification reader through ``spec_parse``; ``spec`` re-exports it, one parser."""
    probe = (
        "import sys; sys.path.insert(0, 'tools/park'); import park; "
        "print('spec' in sys.modules, 'spec_parse' in sys.modules)"
    )
    out = subprocess.run([sys.executable, "-c", probe], cwd=_AKMON, check=True, capture_output=True, text=True)
    assert out.stdout.split() == ["False", "True"], "park loads the leaf and not the tool"
    leaf = sys.modules["spec_parse"]
    for name in ("parse_spec", "tagged_athloses", "read_config", "spec_files", "unaccepted_specs", "SpecError"):
        assert getattr(spec_tool, name) is getattr(leaf, name), f"spec re-exports {name}, it does not redefine it"
    assert spec_tool.spec_texts is leaf.spec_texts


def test_park_has_no_lazy_import_and_no_path_edit_per_call() -> None:
    tree = ast.parse((_AKMON / "tools" / "park" / "park.py").read_text(encoding="utf-8"))
    for function in (node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)):
        for node in ast.walk(function):
            assert not isinstance(node, ast.Import | ast.ImportFrom), f"{function.name} imports inside the call"
            edits = isinstance(node, ast.Call) and ast.unparse(node.func) == "sys.path.insert"
            assert not edits, f"{function.name} edits sys.path per call"


def test_main_usage_errors(capsys: pytest.CaptureFixture[str]) -> None:
    """``show`` takes an athlos or ``--test``: exactly one of them (the JavaScript twin's usage lines match)."""
    for argv, said in (
        (["show"], "one of the arguments athlos --test is required"),
        (["show", "A9.1", "--test", GOOD_TEST], "argument --test: not allowed with argument athlos"),
    ):
        with pytest.raises(SystemExit) as stopped:
            spec_tool.main(argv)
        assert stopped.value.code == 2  # argparse's usage exit
        assert f"show: error: {said}" in capsys.readouterr().err


# R15 the short name (A89.5) ------------------------------------------------------------------------


def _named_x(stage: str = "accepted") -> str:
    """``x.spec.md``: R1 named ``does-one`` and R2 named ``keeps-ground``, with three scenarios, tagged A9.1."""
    body = (
        "### R1-does-one — One · ADDED (D-X (a)) · A9.1\n\nThe check SHALL do one.\n\n"
        f"- **R1.1 — first.** Test: `unit {GOOD_TEST}`.\n\n"
        "### R2-keeps-ground — Title · ADDED (D-X (a)) · A9.1\n\nThe check SHALL keep it.\n\n"
        f"- **R2.1 — first.** Test: `unit {GOOD_TEST}`.\n"
        f"- **R2.2 — second.** Test: `unit {GOOD_TEST}`.\n"
        f"- **R2.3 — third.** Test: `unit {GOOD_TEST}`.\n"
    )
    return _spec_text(body, stage=stage, table="| A9.1 the athlos | R1, R2 |")


_NAMED_STEPS = ("- [x] R1.1", "- [x] R2.1", "- [x] R2.2", "- [x] R2.3")


def test_requirement_needs_name(tmp_path: Path) -> None:
    """R15.1: a heading without a name fails, its fix naming the form ``### R2-<name> — Title``."""
    body = (
        "### R2 — Title · ADDED (ADR 0034/D17) · A9.1\n\nThe check SHALL do two.\n\n"
        f"- **R2.1 — first.** Test: `unit {GOOD_TEST}`.\n"
    )
    found = _check(_project(tmp_path / "a", specs={"x.spec.md": _spec_text(body, table="| A9.1 the athlos | R2 |")}))
    [finding] = _with(found, "name-missing")
    assert finding.severity == "error"
    assert finding.target == "docs/specs/x.spec.md:5"
    assert "### R2-<name> — Title" in finding.fix
    assert findings_module.exit_code(found) == 1
    # a name that is not 2 to 4 lowercase words joined by - fails too, and a good one passes
    for name in ("Keeps-Ground", "keeps", "a-b-c-d-e", "2nd-rule"):
        wrong = _spec_text(body.replace("### R2 —", f"### R2-{name} —"), table="| A9.1 the athlos | R2 |")
        [finding] = _with(_check(_project(tmp_path / name, specs={"x.spec.md": wrong})), "name-form")
        assert name in finding.message
    named = _spec_text(body.replace("### R2 —", "### R2-keeps-ground —"), table="| A9.1 the athlos | R2 |")
    assert _errors(_check(_project(tmp_path / "b", specs={"x.spec.md": named}))) == []


def test_requirement_name_unique(tmp_path: Path) -> None:
    """R15.2: a name two requirements of one specification and its delta files carry fails, naming both."""
    base = _spec_text(
        "### R2-keeps-ground — Two · A9.2\n\nThe check SHALL do two.\n\n"
        f"- **R2.1 — case.** Test: `unit {GOOD_TEST}`.\n",
        stage="landed",
        table="| A9.2 the athlos | R2 |",
    )
    delta = _delta_text(
        "### R5-keeps-ground — Five · ADDED · A9.1\n\nThe check SHALL do five.\n\n"
        f"- **R5.1 — case.** Test: `unit {GOOD_TEST}`.\n"
    )
    found = _check(_project(tmp_path / "a", specs={"x.spec.md": base, "x.A9.1.delta.spec.md": delta}))
    [finding] = _with(found, "requirement-name-twice")
    assert "keeps-ground" in finding.message
    assert "docs/specs/x.spec.md" in finding.message
    assert "docs/specs/x.A9.1.delta.spec.md" in finding.message
    assert "R2" in finding.message
    assert "R5" in finding.message
    assert findings_module.exit_code(found) == 1
    # a MODIFIED requirement keeps its number's name: no clash
    modified = _delta_text(
        "### R2-keeps-ground — Two again · MODIFIED (it says more) · A9.1\n\nThe check SHALL do two.\n\n"
        f"- **R2.1 — case.** Test: `unit {GOOD_TEST}`.\n"
    )
    found = _check(_project(tmp_path / "b", specs={"x.spec.md": base, "x.A9.1.delta.spec.md": modified}))
    assert _with(found, "requirement-name-twice") == []
    # two in one file
    twice = _spec_text(
        "### R1-keeps-ground — One · ADDED (D-X (a)) · A9.1\n\nThe check SHALL do one.\n\n"
        f"- **R1.1 — case.** Test: `unit {GOOD_TEST}`.\n\n"
        "### R2-keeps-ground — Two · ADDED (D-X (a)) · A9.1\n\nThe check SHALL do two.\n\n"
        f"- **R2.1 — case.** Test: `unit {GOOD_TEST}`.\n",
        table="| A9.1 the athlos | R1, R2 |",
    )
    [finding] = _with(_check(_project(tmp_path / "c", specs={"x.spec.md": twice})), "requirement-name-twice")
    assert finding.target == "docs/specs/x.spec.md:11"


def test_citation_name_matches(tmp_path: Path) -> None:
    """R15.3: a citation with the wrong name fails; compounds, code, examples and archives do not."""
    design = (
        "# A design\n\n"
        "It rests on x#R2-old-name.\n"  # line 3: wrong
        "The x#R2-keeps-ground-related rule and x#R2-keeps-ground and x.spec#R2.1-keeps-ground pass.\n"
        "In a span `x#R2-old-name` it is an example.\n"
        "```\nx#R2-old-name\n```\n"
        "A scenario x#R2.3-old-name fails too.\n"  # line 9: wrong
        "A bare x#R2 is a number only.\n"
        "Another y#R2-keeps-ground is a citation of no specification.\n"  # line 11: warning
    )
    files = {
        "docs/design/a.md": design,
        "_aitna/reviews/old.md": "# Old review\n\nIt cited x#R2-old-name.\n",
        "_aitna/experiments/e1.md": "# Results\n\nx#R2-old-name\n",
    }
    found = _check(_project(tmp_path, specs={"x.spec.md": _named_x()}, files=files))
    wrong = _with(found, "citation-name")
    assert [item.target for item in wrong] == ["docs/design/a.md:3", "docs/design/a.md:9"]
    assert "x#R2-keeps-ground" in wrong[0].fix
    assert "x#R2.3-keeps-ground" in wrong[1].fix
    assert all(item.severity == "error" for item in wrong)
    [unknown] = _with(found, "citation-unknown")
    assert unknown.severity == "warn"
    assert unknown.target == "docs/design/a.md:11"
    assert "y#R2-keeps-ground" in unknown.message


def test_step_name_checked(tmp_path: Path) -> None:
    """R15.5: a step's name is checked, a bare step stays valid."""
    steps = {"A9.1": ("- [x] R1.1", "- [x] R2.1-keeps-ground", "- [x] R2.2", "- [ ] R2.3-old-name")}
    found = _check(_project(tmp_path, specs={"x.spec.md": _named_x()}, steps=steps))
    [finding] = _with(found, "step-name")
    assert finding.target.endswith("ATHLOS.md:12")
    assert "R2.3-old-name" in finding.message
    assert "R2.3-keeps-ground" in finding.fix
    assert _with(found, "step-unknown") == []
    assert _with(found, "step-missing") == []
    assert [item.code for item in _errors(found)] == ["spec.step-name"]
    qualified = {"A9.1": ("- [x] R1.1", "- [x] x.spec#R2.1-keeps-ground", "- [x] R2.2", "- [ ] x.spec#R2.3-holds")}
    [finding] = _with(_check(_project(tmp_path / "q", specs={"x.spec.md": _named_x()}, steps=qualified)), "step-name")
    assert "x.spec#R2.3-keeps-ground" in finding.fix


def _git_repo(root: Path) -> None:
    for argv in (
        ["init", "-q", "-b", "main"],
        ["-c", "user.name=t", "-c", "user.email=t@t", "add", "-A"],
        ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "start"],
    ):
        subprocess.run(["git", *argv], cwd=root, check=True, capture_output=True)


def test_rename_rewrites_everywhere(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """R15.6: ``spec rename x#R2 holds-ground --apply`` rewrites the heading, the citation and the step."""
    steps = {"A9.1": ("- [x] R1.1", "- [x] R2.1-keeps-ground", "- [x] R2.2", "- [x] R2.3")}
    files = {"docs/design/a.md": "# A design\n\nIt rests on x#R2-keeps-ground and x#R2.2-keeps-ground.\n"}
    root = _project(tmp_path, specs={"x.spec.md": _named_x()}, steps=steps, files=files)
    _git_repo(root)
    before = {path: path.read_bytes() for path in root.rglob("*.md")}
    assert spec_tool.main(["rename", "x#R2", "holds-ground", "--root", str(root)]) == 0
    preview = capsys.readouterr().out
    assert "docs/specs/x.spec.md" in preview
    assert "docs/design/a.md" in preview
    assert {path: path.read_bytes() for path in root.rglob("*.md")} == before, "a preview writes nothing"
    assert spec_tool.main(["rename", "x#R2", "holds-ground", "--apply", "--root", str(root)]) == 0
    spec_text = (root / "docs/specs/x.spec.md").read_text(encoding="utf-8")
    assert "### R2-holds-ground — Title" in spec_text
    assert "keeps-ground" not in spec_text
    design_text = (root / "docs/design/a.md").read_text(encoding="utf-8")
    assert "x#R2-holds-ground and x#R2.2-holds-ground" in design_text
    athlos_text = (root / "_aitna/.ergon/A9-demo/1/ATHLOS.md").read_text(encoding="utf-8")
    assert "- [x] R2.1-holds-ground" in athlos_text
    log = subprocess.run(["git", "rev-list", "--count", "HEAD"], cwd=root, check=True, capture_output=True, text=True)
    assert log.stdout.strip() == "1", "nothing is committed"
    assert _errors(_check(root)) == []


def test_rename_refuses(tmp_path: Path) -> None:
    """``rename`` refuses a name of the wrong form, a name another requirement holds and an unknown requirement."""
    root = _project(tmp_path, specs={"x.spec.md": _named_x()})
    for target, name, said in (
        ("x#R2", "Holds", "2 to 4 lowercase words"),
        ("x#R2", "does-one", "R1"),
        ("x#R7", "holds-ground", "R7"),
        ("y#R2", "holds-ground", "y"),
    ):
        with pytest.raises(spec_tool.SpecError, match=said):
            spec_tool.plan_rename(root, TEXTS, target, name)


def test_akmon_requirements_named() -> None:
    """R15.7: every requirement of akmon's specifications carries a name of the token's form."""
    unnamed = []
    for path in sorted((_AKMON / "docs" / "specs").rglob("*.spec.md")):
        spec = spec_tool.parse_spec(path.relative_to(_AKMON).as_posix(), path.read_text(encoding="utf-8"))
        unnamed.extend(
            f"{spec.path}:{item.line}"
            for item in spec.requirements
            if not re.fullmatch(r"[a-z][a-z0-9]*(?:-[a-z0-9]+){1,3}", item.name)
        )
    assert unnamed == []
