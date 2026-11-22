# Specification — B5 the specification: its lifecycle, its notation and its check

> **Stage: accepted.** Design: [spec-notation](spec-notation.md). Notation:
> [ADR 0023/D08](../../adr/0023-project-documents-layout.md) — `R<n>` SHALL, scenarios GIVEN / WHEN / THEN, each
> with its test (`unit`, `twin`, `conf`, `live`). The tool ships (design §7), so every `unit` test here has its
> node twin in `js/tools/spec.test.mjs`.

### R1 — A requirement without a scenario, or a scenario without a test, fails · ADDED · A89.1

The check SHALL fail for every requirement with no scenario and every scenario with no test reference.

- **R1.1 — a requirement with no scenario is named.** GIVEN a specification whose `R2` has no `R2.<m>` line ·
  WHEN the check runs · THEN it fails, naming `R2`. Test: `unit meta/tests/test_spec_check.py::test_requirement_without_scenario`.
- **R1.2 — a scenario with no test reference is named.** Test: `unit meta/tests/test_spec_check.py::test_scenario_without_test`.

### R2 — A checked step needs its test; an unchecked one is exempt · ADDED (D-A89-STATE (a)) · A89.1

The check SHALL require the named test to exist for every scenario whose step is checked, and SHALL NOT require it
while the step is unchecked.

- **R2.1 — a checked step whose test is missing fails.** GIVEN `- [x] R1.1` and a scenario naming
  `unit test_x.py::test_missing` that does not exist · THEN the check fails, naming the test. Test: `unit meta/tests/test_spec_check.py::test_checked_step_missing_test`.
- **R2.2 — an unchecked step is exempt.** GIVEN the same scenario and `- [ ] R1.1` · THEN it passes. Test: `unit meta/tests/test_spec_check.py::test_unchecked_step_exempt`.
- **R2.3 — an existing test passes**, for `unit`, `twin` and `conf` references. Test: `unit meta/tests/test_spec_check.py::test_existing_tests_pass`.
- **R2.4 — a `live M<n>` needs its measurement row once checked.** Test: `unit meta/tests/test_spec_check.py::test_live_needs_measurement_row`.

### R3 — An athlos's steps are its scenarios · ADDED (D-A89-STEPS (a)) · A89.1

The check SHALL hold the `R` steps of every athlos equal to the scenarios that belong to it by their tags.

- **R3.1 — a scenario with no step fails.** GIVEN a scenario tagged `A9.1` and no `R` step for it in `9/1`'s
  athlos file · THEN the check fails, naming both. Test: `unit meta/tests/test_spec_check.py::test_scenario_without_step`.
- **R3.2 — a step naming no scenario of its athlos fails.** Test: `unit meta/tests/test_spec_check.py::test_step_without_scenario`.
- **R3.3 — the tags resolve:** a scenario's own tag, else its requirement's first athlos; a range covers every
  athlos in it. Test: `unit meta/tests/test_spec_check.py::test_tag_resolution`.
- **R3.4 — the summary table disagreeing with the tags fails.** Test: `unit meta/tests/test_spec_check.py::test_table_matches_tags`.
- **R3.5 — a specification naming an athlos no plan declares fails.** Test: `unit meta/tests/test_spec_check.py::test_unknown_athlos`.
- **R3.6 — a free-text step is allowed** when it does not start with `R<digit>`. Test: `unit meta/tests/test_spec_check.py::test_free_text_step`.
- **R3.7 — an id resolves in its athlos's specification;** an athlos two specifications tag needs `<spec>#R<n>.<m>`
  steps, and a bare id there fails as ambiguous. Test: `unit meta/tests/test_spec_check.py::test_ambiguous_id`.

### R4 — The stage line governs the document · ADDED (D-A89-ARCHIVE (a)) · A89.1

The check SHALL read the stage line and SHALL fail a checked step in a specification that is neither `accepted` nor
`landed`, and a `landed` specification that keeps a delta marker or a scenario without an existing test.

- **R4.1 — a checked step under `proposed` fails.** Test: `unit meta/tests/test_spec_check.py::test_step_before_acceptance`.
- **R4.2 — `landed` with a marker left fails.** Test: `unit meta/tests/test_spec_check.py::test_landed_keeps_no_marker`.
- **R4.3 — `landed` needs every test to exist.** Test: `unit meta/tests/test_spec_check.py::test_landed_needs_every_test`.
- **R4.4 — the markers parse:** `ADDED`, `ADDED (<ground>)`, `MODIFIED (<statement>)`, `REMOVED (<statement>)`; anything else
  fails. Test: `unit meta/tests/test_spec_check.py::test_markers`.
- **R4.5 — a `MODIFIED` naming another specification's requirement lists that one as stale** until the
  modifying one lands. Test: `unit meta/tests/test_spec_check.py::test_modified_marks_stale`.
- **R4.6 — an `accepted` specification keeping an `[OPEN D-…]` marker fails, naming the code;** under `proposed`
  the marker is listed, not failed. Test: `unit meta/tests/test_spec_check.py::test_open_marker`.

### R5 — The check ships and runs with the project's checks · ADDED · A89.1

The check SHALL ship with its JavaScript twin, read the paths the project's record names, run as one of the
project's checks, and name the fix in every finding.

- **R5.1 — it reads the paths the record names.** GIVEN `[spec] paths = ["specs/*.spec.md"]` in a project's
  record · WHEN `akmon tool spec check` runs · THEN it reads only those. Test: `conf meta/conformance/scenarios/tools/spec-check-paths.toml`.
- **R5.2 — akmon registers it.** GIVEN `meta/.akmon.toml` · WHEN `akmon check` runs · THEN the check is one of
  its checks. Test: `unit meta/tests/test_spec_check.py::test_registered_in_check_table`.
- **R5.3 — the two implementations answer alike.** Test: `conf meta/conformance/scenarios/tools/spec-check-findings.toml`.
- **R5.4 — the track's own specifications pass.** GIVEN `docs/design/work-orchestration/` · WHEN the check runs ·
  THEN it passes. Test: `unit meta/tests/test_spec_check.py::test_track_specs_pass`.
- **R5.5 — every finding names the file, the line, the rule and its fix.** GIVEN a requirement with no scenario ·
  WHEN the check runs · THEN its finding says which line to add. Test: `unit meta/tests/test_spec_check.py::test_finding_names_fix`.
- **R5.6 — a reference resolves from the project root.** GIVEN `unit meta/tests/test_x.py::test_a`, `unit
  test_x.py::test_a` with `[test] root = "meta/tests"`, and `unit /home/me/repo/meta/tests/test_x.py::test_a` · WHEN
  the check runs · THEN the first two resolve and the absolute one fails, its finding naming the path to write.
  Test: `unit meta/tests/test_spec_check.py::test_reference_from_project_root`.
- **R5.7 — with no plans, the plan rules are skipped in one line.** GIVEN no ergon root · WHEN the check runs ·
  THEN the steps-against-scenarios and declared-athlos rules are skipped and one line names them; the other rules
  run. Test: `unit meta/tests/test_spec_check.py::test_no_plans_skips_plan_rules`.

### R6 — The cycle reaches an agent through its carriers · ADDED · A89.2

`pipelines/spec-flow.md` SHALL own the cycle and the scale, the other carriers SHALL name or route to its
stages without restating them, and the tool SHALL show an athlos's state and land a specification
(D-A89-CARRIER (a), design §8).

- **R6.1 — the pipeline owns the cycle and the scale.** GIVEN `pipelines/spec-flow.md` · THEN it holds stages
  0–6, each with its carrier and its exit, and the scale table of design §3.1. Test:
  `unit meta/tests/test_spec_flow.py::test_pipeline_owns_cycle_and_scale`.
- **R6.2 — the three pipelines name their stages and restate none.** GIVEN design-flow, code-flow and
  review-flow · THEN each links to the spec-flow stage it serves, and none carries the scale table or a stage's
  exit. Test: `unit meta/tests/test_spec_flow.py::test_pipelines_link_not_restate`.
- **R6.3 — the architect, engineer and review roles name their stages.** Test:
  `unit meta/tests/test_spec_flow.py::test_roles_name_stages`.
- **R6.4 — the skill `spec` routes and owns no rule.** GIVEN `skills/spec/SKILL.md` · THEN its verbs `explore`,
  `propose`, `apply`, `verify` and `land` each name a tool command or a spec-flow stage, and it holds no SHALL
  sentence and no scale table. Test: `unit meta/tests/test_spec_flow.py::test_skill_routes_only`.
- **R6.5 — `show <athlos>` prints each step's scenario and its derived state.** GIVEN an athlos with a checked
  step whose test passes, a checked one whose test is missing and an unchecked one · WHEN `akmon tool spec show
  <athlos>` runs · THEN it prints `done`, `failing` and `open` for them (design §5.2). Test:
  `conf meta/conformance/scenarios/tools/spec-show.toml`.
- **R6.6 — `land <spec>` previews, and with `--apply` resolves the markers and commits nothing.** GIVEN an
  accepted specification whose athloses are done · WHEN `land` runs · THEN it prints the resolution of design §6
  steps 1 and 5; with `--apply` it writes them and prints the owner's commit. Test:
  `unit meta/tests/test_spec_check.py::test_land_preview_and_apply`.
- **R6.7 — `park hold` refuses an athlos that is not ready:** its specification not `accepted`, an athlos it comes
  after not done, or no declared paths (the ready rule of [sessions-and-checkpoints](sessions-and-checkpoints.md)
  §3.7). GIVEN an athlos whose steps name a `proposed` specification · WHEN `park hold` takes its lease · THEN it refuses in one line naming the
  specification. Test: `unit meta/tests/test_park.py::test_hold_needs_accepted_spec`.
- **R6.8 — `akmon init` offers the check** to a consumer: its `[check]` gains the `spec` line, and `[spec] paths`
  its default. Test: `unit meta/tests/test_init.py::test_offers_spec_check`; `conf meta/conformance/scenarios/cli/init-spec-check.toml`.

| Athlos | Requirements |
|---|---|
| A89.1 the check, shipped, with its twin and its registration | R1–R5 |
| A89.2 the carriers: the pipeline, the roles, the skill, `show`, `land`, `park`'s gate (after A89.1) | R6 |
