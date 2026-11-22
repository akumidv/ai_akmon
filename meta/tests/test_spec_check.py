"""A89.1: ``tools/spec.py check`` — the specification check, one test per scenario of the spec's R1 to R5.

The scenarios are in ``docs/design/work-orchestration/spec-notation.spec.md``. Each test builds a small
project in a temporary folder (an ``AGENTS.md``-less ``_aitna`` layout with a record, specification
files and, where the rule reads plans, an ergon) and runs the check on it.
"""

from __future__ import annotations

import importlib.util
import sys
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
TEXTS = spec_tool._texts()

RECORD = "_aitna/.akmon.toml"
MEASUREMENTS = "_aitna/MEASUREMENTS.md"
TEST_FILE = "tests/test_x.py"
GOOD_TEST = f"{TEST_FILE}::test_a"
DEFAULT_BODY = f"""### R1 — One · ADDED · A9.1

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
    """A project: specs under ``docs/design/``, the ergon ``A9-demo`` when ``steps`` is given, other files as named.

    ``files`` may carry the record (``RECORD``) and the measurements file (``MEASUREMENTS``) by their paths.
    """
    _write(root, RECORD, "")
    for name, text in (specs if specs is not None else {"a.spec.md": _spec_text()}).items():
        _write(root, f"docs/design/{name}", text)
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
    body = DEFAULT_BODY + "\n### R2 — Two · ADDED · A9.1\n\nThe check SHALL do two.\n"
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
    body = """### R1 — One · ADDED · A9.1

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
    body = """### R1 — One · ADDED · A9.1, A9.2

The check SHALL do one.

- **R1.1 — untagged: the first athlos.** Test: `unit a.py::test_a`.
- **R1.2 — tagged.** Test: `unit a.py::test_a`. · A9.2

### R2 — Two · ADDED · A9.1\u2013A9.3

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


_LANDED_BODY = f"""### R1 — One · A9.1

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
        "a.spec.md", "### R1 — T · MODIFIED (the rule · of (the other) doc) · A9.1\n### R2 — T · WRONG · A9.1\n"
    )
    assert [item.marker for item in parsed.requirements] == ["MODIFIED (the rule · of (the other) doc)", "WRONG"]
    assert parsed.requirements[0].groups == (("A9.1",),)


def test_marker_findings(tmp_path: Path) -> None:
    body = DEFAULT_BODY.replace("ADDED", "WRONG")
    found = _check(_project(tmp_path, specs={"a.spec.md": _spec_text(body)}))
    [finding] = _with(found, "marker")
    assert "WRONG" in finding.message


def _modified_specs(stage: str) -> dict[str, str]:
    modifying = DEFAULT_BODY.replace("ADDED", "MODIFIED (a.spec R1: the first rule)")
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
    body = "\n" + DEFAULT_BODY + "\n### R2 — Two · ADDED · A9.1\n\nThe check SHALL do two.\n"
    found = _check(_project(tmp_path, specs={"a.spec.md": _spec_text(body)}))
    [finding] = _with(found, "requirement-no-scenario")
    file, _, line = finding.target.rpartition(":")
    text = (tmp_path / file).read_text(encoding="utf-8").split("\n")
    assert file == "docs/design/a.spec.md"
    assert text[int(line) - 1].startswith("### R2 ")
    assert 'add a line "- **R2.1 — ' in finding.fix
    assert all(item.fix for item in found)
    rendered = findings_module.render(finding)
    assert "spec.requirement-no-scenario" in rendered
    assert "docs/design/a.spec.md" in rendered


def test_reference_from_project_root(tmp_path: Path) -> None:
    absolute = f"/home/me/repo/{TEST_FILE.replace('tests/', 'meta/tests/')}::test_a"
    body = f"""### R1 — One · A9.1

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
    body = DEFAULT_BODY.replace(GOOD_TEST, f"{TEST_FILE}::test_missing") + "\n### R2 — Two · ADDED · A9.1\n\nSHALL.\n"
    found = _check(_project(tmp_path, specs={"a.spec.md": _spec_text(body, table="| A9.1 the athlos | R1 |")}))
    [skipped] = _with(found, "plans-skipped")
    assert "steps-against-scenarios" in skipped.message
    assert "declared-athlos" in skipped.message
    assert skipped.severity == "ok"
    assert _with(found, "athlos-unknown") == []
    assert _with(found, "step-missing") == []
    assert _with(found, "test-missing") == []  # no plans: every step reads as unchecked
    assert _with(found, "requirement-no-scenario")  # the other rules still run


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
