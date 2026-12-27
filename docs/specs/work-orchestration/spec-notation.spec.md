# Specification — B5 the specification: its lifecycle, its notation and its check

> **Stage: landed.** Design: [spec-notation](../../design/work-orchestration/spec-notation.md). Notation:
> [ADR 0023/D08](../../adr/0023-project-documents-layout.md) — `R<n>` SHALL, scenarios GIVEN / WHEN / THEN, each
> with its test (`unit`, `twin`, `conf`, `live`). The tool ships (design §7), so every `unit` test here has its
> node twin in `js/tools/spec.test.mjs`.

### R1-scenario-and-test — A requirement without a scenario, or a scenario without a test, fails · ground D-ORCH-SPEC (a) · A89.1

The check SHALL fail for every requirement with no scenario and every scenario with no test reference.

- **R1.1 — a requirement with no scenario is named.** GIVEN a specification whose `R2` has no `R2.<m>` line ·
  WHEN the check runs · THEN it fails, naming `R2`. Test: `unit meta/tests/test_spec_check.py::test_requirement_without_scenario`.
- **R1.2 — a scenario with no test reference is named.** Test: `unit meta/tests/test_spec_check.py::test_scenario_without_test`.

### R2-checked-step-test — A checked step needs its test; an unchecked one is exempt · ground D-A89-STATE (a) · A89.1

The check SHALL require the named test to exist for every scenario whose step is checked, and SHALL NOT require it
while the step is unchecked.

- **R2.1 — a checked step whose test is missing fails.** GIVEN `- [x] R1.1` and a scenario naming
  `unit test_x.py::test_missing` that does not exist · THEN the check fails, naming the test. Test: `unit meta/tests/test_spec_check.py::test_checked_step_missing_test`.
- **R2.2 — an unchecked step is exempt.** GIVEN the same scenario and `- [ ] R1.1` · THEN it passes. Test: `unit meta/tests/test_spec_check.py::test_unchecked_step_exempt`.
- **R2.3 — an existing test passes**, for `unit`, `twin` and `conf` references. Test: `unit meta/tests/test_spec_check.py::test_existing_tests_pass`.
- **R2.4 — a `live M<n>` needs its measurement row once checked.** Test: `unit meta/tests/test_spec_check.py::test_live_needs_measurement_row`.

### R3-steps-are-scenarios — An athlos's steps are its scenarios · ground D-A89-STEPS (a) · A89.1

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

### R4-stage-governs — The stage line governs the document · ground D-A89-ARCHIVE (a) · A89.1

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

### R5-check-ships — The check ships and runs with the project's checks · ground D-A89-FIRST (a) · A89.1

The check SHALL ship with its JavaScript twin, read the paths the project's record names, run as one of the
project's checks, and name the fix in every finding.

- **R5.1 — it reads the paths the record names.** GIVEN `[spec] paths = ["specs/*.spec.md"]` in a project's
  record · WHEN `akmon tool spec check` runs · THEN it reads only those. Test: `conf meta/conformance/scenarios/tools/spec-check-paths.toml`.
- **R5.2 — akmon registers it.** GIVEN `meta/.akmon.toml` · WHEN `akmon check` runs · THEN the check is one of
  its checks. Test: `unit meta/tests/test_spec_check.py::test_registered_in_check_table`.
- **R5.3 — the two implementations answer alike.** Test: `conf meta/conformance/scenarios/tools/spec-check-findings.toml`.
- **R5.4 — the track's own specifications pass.** GIVEN `docs/specs/work-orchestration/` · WHEN the check runs ·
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

### R6-carriers-reach-agent — The cycle reaches an agent through its carriers · ground D-A89-CARRIER (a) · A89.2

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
- **R6.6 — `land <athlos>` previews, and with `--apply` lands that athlos only and commits nothing.** GIVEN an
  accepted specification with requirements tagged `A9.1` and `A9.2`, A9.1 done · WHEN `land A9.1` runs · THEN it
  prints the resolution of the markers tagged `A9.1` only, and the design sections and documents to follow
  (design §6, §6.1); with `--apply` it writes them, leaves `A9.2`'s markers, sets `Stage: landed` only when no
  marker is left, and prints the commit to make. Test:
  `unit meta/tests/test_spec_check.py::test_land_preview_and_apply`.
- **R6.7 — `park hold` refuses an athlos that is not ready:** its specification not `accepted`, an athlos it comes
  after not done, or no declared paths (the ready rule of [sessions-and-checkpoints](../../design/work-orchestration/sessions-and-checkpoints.md)
  §3.7). GIVEN an athlos whose steps name a `proposed` specification · WHEN `park hold` takes its lease · THEN it refuses in one line naming the
  specification. Test: `unit meta/tests/test_park.py::test_hold_needs_accepted_spec`.
- **R6.9 — a large change carries its specification first** (D-A89-SPEC-FIRST (a), design §6.3). GIVEN
  `pipelines/spec-flow.md` · THEN its large row says the accepted specification reaches the target before the
  implementation athloses, which branch from it. Test:
  `unit meta/tests/test_spec_flow.py::test_pipeline_large_change_spec_first`.
- **R6.10 — the implement stage starts clean** (D-A89-FRESH-SESSION (a), design §6.4). GIVEN
  `pipelines/spec-flow.md` · THEN stage 3 says the accepted specification is committed first and the
  implementation starts in a fresh session from the brief. Test:
  `unit meta/tests/test_spec_flow.py::test_pipeline_implement_starts_fresh`.
- **R6.11 — a requirement shared by several athloses lands with the last of them** (D-A89-MULTI-ATHLOS (a),
  design §6.1). GIVEN `### R1 — … · ADDED · A9.1, A9.2` whose scenario R1.2 is tagged `· A9.2` and still open,
  A9.1 done · WHEN `land A9.1 --apply` runs · THEN R1 keeps its marker, the stage is not `landed`, and the output
  names `A9.2` as what R1 waits for; once A9.2 is done, `land A9.2 --apply` resolves it. Test:
  `unit meta/tests/test_spec_check.py::test_land_shared_requirement_waits`.
- **R6.12 — a removed requirement's steps leave with it** (D-A89-REMOVED-STEPS (a), design §6.1). GIVEN a
  delta `REMOVED` R3 tagged `A9.1` and A9.1's file holding the step `R3.1` · WHEN `land A9.1 --apply` runs ·
  THEN R3 and the step `R3.1` are gone, and the check reports no finding. Test:
  `unit meta/tests/test_spec_check.py::test_land_removed_drops_steps`.
- **R6.8 — `akmon init` offers the check** to a consumer: its `[check]` gains the `spec` line, and `[spec] paths`
  its default. Test: `unit meta/tests/test_init.py::test_offers_spec_check`; `conf meta/conformance/scenarios/cli/init-spec-check.toml`.

### R7-specs-home — A specification lives in `docs/specs/`, its folders repeating `docs/design/` · ground D-A89-SPEC-HOME, D-A89-SPEC-LAYOUT (a) · A89.3

The check's default `[spec] paths` SHALL be `docs/specs/**/*.spec.md`; every specification of akmon SHALL live
under `docs/specs/`, in the folder that repeats its design's; and a specification's file name SHALL be unique
across the paths the record names (design §4.1).

- **R7.1 — the default reads `docs/specs/`.** GIVEN a record with no `[spec] paths`, a specification in
  `docs/specs/a/` and another in `docs/design/a/` · WHEN `akmon tool spec check` runs · THEN it reads the first and
  not the second. Test: `conf meta/conformance/scenarios/tools/spec-check-default-home.toml`.
- **R7.2 — akmon's specifications have moved.** GIVEN the tree · THEN no `*.spec.md` is under `docs/design/`; each
  one is at `docs/specs/<its design's folder>/<subject>.spec.md`, its `Design:` link resolves, and its design
  links to it. Test: `unit meta/tests/test_spec_check.py::test_specs_live_in_docs_specs`.
- **R7.3 — a file name used twice fails.** GIVEN `docs/specs/a/x.spec.md` and `docs/specs/b/x.spec.md` · WHEN the
  check runs · THEN it fails, naming both paths. Test: `unit meta/tests/test_spec_check.py::test_spec_name_unique`.

### R8-delta-file — A change to a landed specification is a delta file · ground D-A89-SPEC-DELTA (b) · A89.3

The check SHALL read `<subject>.<id>.delta.spec.md` as a delta of the `<subject>.spec.md` beside it: with its own
stage, `proposed` or `accepted`; with its `ADDED` numbers above every number of its specification and of every
other open delta of it; with each `MODIFIED` or `REMOVED` naming a number its specification holds. Landing SHALL
merge a delta into its specification and delete it (design §4.2, §6).

- **R8.1 — a delta is read with its specification.** GIVEN a landed `x.spec.md` with R1–R3 and an accepted
  `x.A9.1.delta.spec.md` with R4 `ADDED` tagged `A9.1` · WHEN the check runs · THEN it passes, and A9.1's step
  `R4.1` resolves in the delta. Test: `unit meta/tests/test_spec_check.py::test_delta_read_with_its_spec`.
- **R8.2 — a delta of a missing or unlanded specification fails.** GIVEN a delta whose `x.spec.md` is absent, or
  `accepted` · WHEN the check runs · THEN it fails, naming the specification. Test:
  `unit meta/tests/test_spec_check.py::test_delta_needs_landed_spec`.
- **R8.3 — a colliding number fails.** GIVEN two open deltas of `x.spec.md` that both add R4, or one that adds R2
  which `x.spec.md` holds · WHEN the check runs · THEN it fails, naming both files and the next free number. Test:
  `unit meta/tests/test_spec_check.py::test_delta_numbers_unique`.
- **R8.4 — a change to a number the specification lacks fails.** GIVEN a delta with `R9 · MODIFIED (…)` against a
  specification of R1–R3 · WHEN the check runs · THEN it fails. Test:
  `unit meta/tests/test_spec_check.py::test_delta_changes_an_existing_number`.
- **R8.5 — a delta is never `landed`.** GIVEN a delta whose stage line says `landed` · WHEN the check runs · THEN it
  fails, saying that landing deletes it. Test: `unit meta/tests/test_spec_check.py::test_delta_never_landed`.
- **R8.6 — the two implementations answer alike on deltas.** Test:
  `conf meta/conformance/scenarios/tools/spec-check-delta.toml`.
- **R8.7 — `land` merges a delta and deletes it.** GIVEN an accepted delta `x.A9.1.delta.spec.md`, A9.1 done ·
  WHEN `land A9.1 --apply` runs · THEN its requirements take their places in the specification in number order with their
  markers resolved, the delta file is deleted, and nothing is committed. Test:
  `unit meta/tests/test_spec_check.py::test_land_merges_delta`. · A89.2
- **R8.8 — a delta is named by its athlos only** (D-A89-DELTA-BY-ERGON (a)). GIVEN `x.A9.delta.spec.md` beside a
  landed `x.spec.md` · WHEN the check runs · THEN it fails with `delta-name`, its fix naming the form
  `x.A9.1.delta.spec.md`; `x.A9.1.delta.spec.md` passes. Test:
  `unit meta/tests/test_spec_check.py::test_delta_named_by_athlos`. · A89.4

### R9-test-traces-intent — A test traces back to its intent · ground D-A89-SPEC-TRACE (a) · A89.3

Every `ADDED` requirement of a specification, not of a delta, SHALL name its ground; and `akmon tool spec show
--test <file>::<name>` SHALL print the scenario that names the test, its requirement, the requirement's ground and
athloses, and the specification's design — read from the references, none written in the test (design §4, §8).

- **R9.1 — a specification's `ADDED` without a ground fails; a delta's passes.** GIVEN `### R1 — … · ADDED · A9.1`
  in a specification and the same line in a delta · WHEN the check runs · THEN the first fails, its finding naming
  the form `ADDED (<decision>)`, and the second passes. Test: `unit meta/tests/test_spec_check.py::test_ground_required`.
- **R9.2 — `show --test` prints the way back.** GIVEN a scenario `R2.1` of `x.spec.md` naming `unit
  meta/tests/test_x.py::test_a`, its requirement `ADDED (ADR 0034/D17)` tagged `A9.1` · WHEN `akmon tool spec show
  --test meta/tests/test_x.py::test_a` runs · THEN it prints `x#R2.1`, the requirement's title, `ADR 0034/D17`,
  `A9.1` and the design's path; for a test no scenario names it says so and exits 1. Test:
  `conf meta/conformance/scenarios/tools/spec-show-test.toml`.
- **R9.3 — the ground rule can wait, never go silent** (D-A89-REQUIRE-GROUND (a), design §7). GIVEN `[spec]
  require_ground = false` and `### R1 — … · ADDED · A9.1` in a specification · WHEN the check runs · THEN it
  passes, and prints a warning for R1 naming the form `ADDED (<decision>)`. Test:
  `unit meta/tests/test_spec_check.py::test_ground_off_warns`.

### R10-fixed-forward — No merge request before landing; a later change is fixed forward · ground D-A89-LAND-UNIT (a), D-A89-LAND-LAST (a) · A89.4

`akmon tool spec pack <athlos>` SHALL fail a job branch whose athlos's requirements keep a marker or whose delta
file remains, and a branch with a commit after its last landing commit that touches the contract — the
specification, its delta, or a test a scenario of that athlos names; each finding SHALL name the fix forward and
SHALL NOT propose rewriting history (design §6.1).

- **R10.1 — an unlanded athlos is refused.** GIVEN a job branch of A9.1 whose `R4` still reads `ADDED` · WHEN
  `spec pack A9.1` runs · THEN it fails, naming `R4` and `spec land A9.1`. Test:
  `unit meta/tests/test_spec_pack.py::test_unlanded_athlos_refused`.
- **R10.2 — a contract change after landing is fixed forward.** GIVEN a landing commit, then a commit that edits
  a test a scenario of A9.1 names · WHEN `spec pack A9.1` runs · THEN it fails, its finding saying to mark the
  requirement `MODIFIED` under `A9.1` and land again, and naming no reset, rebase or amend. Test:
  `unit meta/tests/test_spec_pack.py::test_change_after_landing_fixed_forward`.
- **R10.3 — ordinary commits after landing pass.** GIVEN a landing commit, then a merge of the target branch and a
  commit touching no specification and no named test · WHEN `spec pack A9.1` runs · THEN it passes. Test:
  `unit meta/tests/test_spec_pack.py::test_ordinary_commits_after_landing_pass`.

### R11-three-texts — The review reads three texts against the target · ground D-A89-PACK (a), D-A89-4-TARGET (b) · A89.4

`spec pack <athlos>` SHALL ask for the target branch to be merged in when its head is not an ancestor of the
branch's head, SHALL carry each changed specification at the merge base, at the parent of the last landing commit
with its delta, and at the head, and SHALL report a `MODIFIED` or `REMOVED` quote that differs from the target's
text and an `ADDED` number whose block in the target differs from the one at the merge base (design §6.2).

`spec pack` SHALL take as the target `--target BRANCH`, else the record's `[git] default_branch`, else the remote's HEAD, else the local `origin/HEAD`, else the first of `develop`, `main`, `master` that exists; when none is found it SHALL fail naming `[git] default_branch` and `--target`.

- **R11.1 — a stale target is named.** GIVEN a target branch with a commit the job branch lacks · WHEN `spec
  pack` runs · THEN it fails, asking to merge the target first. Test:
  `unit meta/tests/test_spec_pack.py::test_stale_target_named`.
- **R11.2 — the three texts are carried.** GIVEN a branch with a delta and its landing commit · WHEN `spec pack`
  runs · THEN its output holds the specification at the merge base, the specification and the delta as reviewed,
  and the landed one at the head. Test: `unit meta/tests/test_spec_pack.py::test_three_texts`.
- **R11.3 — a change that the target already moved is a finding.** GIVEN a `MODIFIED` quote that no longer
  matches the target's sentence, and an `ADDED R7` where the target gained another `R7` after the merge base · WHEN `spec pack` runs · THEN both
  are findings, the second naming the next free number. Test:
  `unit meta/tests/test_spec_pack.py::test_findings_against_target`.
- **R11.4 — the two implementations answer alike.** Test: `conf meta/conformance/scenarios/tools/spec-pack.toml`.
- **R11.5 — `--target` names the target.** GIVEN a record with `[git] default_branch = "main"`, a remote whose HEAD
  is `main`, and a stale `develop` · WHEN `spec pack --target develop` runs · THEN the target it names is `develop`.
  Test: `unit meta/tests/test_spec_pack.py::test_target_option_wins`.
- **R11.6 — the record's key names the target before the remote does, and is read strictly.** GIVEN `[git]
  default_branch = "develop"` and a remote whose HEAD is `main` · WHEN `spec pack` runs with no `--target` · THEN the
  target is `develop`; a key that is not a string fails, naming `default_branch`. Test:
  `unit meta/tests/test_spec_pack.py::test_target_key_wins_over_the_remote`; `unit
  meta/tests/test_spec_pack.py::test_target_key_is_read_strictly`; `conf
  meta/conformance/scenarios/tools/spec-pack-target-key.toml`.
- **R11.7 — the remote's HEAD names the target.** GIVEN no `--target` and no key, and a remote whose HEAD is
  `develop` · WHEN `spec pack` runs · THEN the target is `develop`. Test:
  `unit meta/tests/test_spec_pack.py::test_target_is_the_remotes_head`.
- **R11.8 — the remote that does not answer leaves the local fallback.** GIVEN no `--target`, no key and an
  unreachable remote · WHEN `spec pack` runs · THEN the target is the local `origin/HEAD`; with no remote at all it is
  the first of `develop`, `main`, `master` that exists. Test:
  `unit meta/tests/test_spec_pack.py::test_target_falls_back_to_the_local_origin_head`; `unit
  meta/tests/test_spec_pack.py::test_target_falls_back_to_the_first_local_default`.
- **R11.9 — no target found names its fix.** GIVEN no `--target`, no key, no remote and none of `develop`, `main`,
  `master` · WHEN `spec pack` runs · THEN it exits 2, its message naming `[git] default_branch` and `--target`. Test:
  `unit meta/tests/test_spec_pack.py::test_no_target_names_its_fix`; `conf
  meta/conformance/scenarios/tools/spec-pack-target-missing.toml`.

### R12-drift-needs-marker — A landed scenario's test changes only with a marker · ground D-A89-DRIFT (a) · A89.4

`spec check --base <ref>` SHALL fail a test that a landed requirement's scenario names, changed or deleted since
`<ref>`, while no requirement tagged with the branch's athlos (read from the branch name) marks that requirement
`MODIFIED` or `REMOVED`; `<ref>` SHALL default to the merge base with the target branch; a Python test SHALL be
compared by its function's source, any other by its file (design §7).

- **R12.1 — a changed test without a marker fails.** GIVEN landed `R2.1` naming `unit
  meta/tests/test_x.py::test_a`, and `test_a`'s body changed since the base · WHEN `spec check --base` runs on
  branch `_aitna/A9-x.1` · THEN it fails, naming `R2`, the test and the marker to write. Test:
  `unit meta/tests/test_spec_check.py::test_drift_without_marker`.
- **R12.2 — the same change under a marker passes.** GIVEN `R2 · MODIFIED (…) · A9.1` · THEN it passes. Test:
  `unit meta/tests/test_spec_check.py::test_drift_with_marker`.
- **R12.3 — a neighbour's edit is not drift.** GIVEN a change to `test_b` in the same file only · THEN it passes.
  Test: `unit meta/tests/test_spec_check.py::test_drift_function_scoped`.

### R13-ground-stage — A specification never runs ahead of its decision · ground D-A89-GROUND-STAGE (a) · A89.4

The check SHALL fail an `accepted` or `landed` specification whose requirement names as its ground an ADR block
that is not accepted, and SHALL NOT fail it under `proposed` (design §7).

- **R13.1 — a ground on a proposed block fails once accepted.** GIVEN `ADDED (ADR 0099/D02)` where ADR 0099's
  status does not accept D02, in an `accepted` specification · WHEN the check runs · THEN it fails, naming the
  block. Test: `unit meta/tests/test_spec_check.py::test_ground_block_accepted`.
- **R13.2 — under `proposed` it passes.** Test: `unit meta/tests/test_spec_check.py::test_ground_block_proposed_spec`.

### R14-keeps-ground — A landed requirement keeps its ground · ground D-A89-LAND-GROUND (a) · A89.4

`akmon tool spec land <athlos>` SHALL turn `ADDED (<decision>)` into `· ground <decision>` and SHALL NOT drop the
ground; the check SHALL read `ground` as no marker, and `show --test` and the ground's stage (R13) SHALL read it as
they read the marker's ground (design §4, §6).

- **R14.1 — landing keeps the ground.** GIVEN `### R2-keeps-ground — … · ADDED (ADR 0034/D17) · A9.1` with every step of
  `A9.1` done · WHEN `land A9.1 --apply` runs · THEN the line reads `### R2-keeps-ground — … · ground ADR 0034/D17 · A9.1`.
  Test: `unit meta/tests/test_spec_check.py::test_land_keeps_ground`.
- **R14.2 — a landed specification with a ground passes.** GIVEN `Stage: landed` and a requirement `· ground
  ADR 0034/D17 · A9.1` · WHEN the check runs · THEN it reports no marker left. Test: `unit
  meta/tests/test_spec_check.py::test_landed_ground_is_no_marker`.
- **R14.3 — the way back survives landing.** GIVEN R14.1's landed line and a scenario naming `unit
  meta/tests/test_x.py::test_a` · WHEN `show --test meta/tests/test_x.py::test_a` runs · THEN it prints
  `ADR 0034/D17`. Test: `conf meta/conformance/scenarios/tools/spec-show-test-landed.toml`.

### R15-one-token-name — A requirement and an athlos are one token, number first, the name checked · ground D-A89-REQ-ID (a), D-A89-REQ-ID-ADJUST (a) · A89.5

A requirement's heading SHALL carry the token `R<n>-<name>`, its name unique within its specification and its
delta files; a citation and a step SHALL be the token `<number>[.<sub>]-<name>` or the bare number, and the check
SHALL fail one whose name is not the definition's, resolving a token by the longest known name and skipping code,
examples and archived records; `spec rename` SHALL rewrite a name everywhere; tools SHALL print a requirement and
an athlos alike, the token and then the title, and SHALL match by the number only (design §4, §4.3, §5.1).

- **R15.1 — a heading without a name fails.** GIVEN `### R2 — Title · ADDED (ADR 0034/D17) · A9.1` · WHEN the
  check runs · THEN it fails, its fix naming the form `### R2-<name> — Title`. Test:
  `unit meta/tests/test_spec_check.py::test_requirement_needs_name`.
- **R15.2 — a name used twice in one specification fails.** GIVEN `R2-keeps-ground` in `x.spec.md` and
  `R5-keeps-ground` in `x.A9.1.delta.spec.md` · WHEN the check runs · THEN it fails, naming both. Test:
  `unit meta/tests/test_spec_check.py::test_requirement_name_unique`.
- **R15.3 — a citation with the wrong name fails; compounds, code and archives do not.** GIVEN `docs/design/a.md`
  citing x#R2-old-name, the R2 of `x.spec.md` named `keeps-ground` · WHEN the check runs · THEN it fails at that
  line, its fix naming `x#R2-keeps-ground`; prose `x#R2-keeps-ground-related`, the same wrong citation inside a code
  span or a fenced block, and one in an archived review pass; a citation of an unknown specification is a warning.
  Test: `unit meta/tests/test_spec_check.py::test_citation_name_matches`.
- **R15.4 — the tools print a requirement and an athlos alike.** GIVEN R15.1's specification with a name and an
  athlos `A9.1` whose file is named `demo` and whose plan line reads `the demo` · WHEN `show A9.1` runs · THEN its
  lines carry `A9.1-demo — the demo` and `R2-keeps-ground — Title`. Test:
  `conf meta/conformance/scenarios/tools/spec-show-names.toml`.
- **R15.5 — a step's name is checked, a bare step stays valid.** GIVEN the steps `- [x] R2.1-keeps-ground`,
  `- [x] R2.2` and `- [ ] R2.3-old-name` · WHEN the check runs · THEN the first two match their scenarios and the
  third fails, naming `R2.3-keeps-ground`. Test: `unit meta/tests/test_spec_check.py::test_step_name_checked`.
- **R15.6 — `spec rename` rewrites a name everywhere.** GIVEN R2 named `keeps-ground`, cited in a design and
  written in a step · WHEN `akmon tool spec rename x#R2 holds-ground --apply` runs · THEN the heading, the citation
  and the step carry `R2-holds-ground`, nothing is committed, and the check passes. Test:
  `unit meta/tests/test_spec_check.py::test_rename_rewrites_everywhere`.
- **R15.7 — every requirement of akmon's specifications has its name.** GIVEN `docs/specs/**` · WHEN the check
  runs · THEN no requirement lacks a name. Test: `unit meta/tests/test_spec_check.py::test_akmon_requirements_named`.

### R16-verify-runs-tests — `spec verify` runs the tests of an athlos's scenarios and reports each · ground D-A89-STATE (a), D-A89-CARRIER (a), D-C254-SHAPE (a) · A89.6

`akmon tool spec verify <athlos>` SHALL run each `unit` test of the scenarios the athlos's steps name through the
project's runner, `[test].runner` of the record, with the test's id appended, one run for each scenario, and SHALL
print one line for each step with its state: `pass` or `fail` for a scenario it ran, the runner's command and the
tail of its output under a failing one; `open` for an unchecked step whose test is not written; `missing` for a
checked step whose test is not there; `not run` with the reason for a `twin`, `conf` or `live` reference and for a
step that names no scenario, a `live` one naming whether its measurement row exists. It SHALL exit 1 when a checked
step's scenario fails, is missing or its runner cannot start, and 0 otherwise; when a run ends, by itself or by its
time limit, every process it started in its process group SHALL be stopped before the next run (design §5.2).

- **R16.1 — each scenario is run and reported.** GIVEN an athlos `A9.1` with the checked steps `R2.1` and `R2.2`,
  R2.1's `unit` test passing and R2.2's failing, and the record's runner · WHEN `spec verify A9.1` runs · THEN
  R2.1's line says `pass`, R2.2's says `fail` with the runner's command and its output's tail under it, the
  summary counts one of each, and the exit is 1. Test: `unit meta/tests/test_spec_verify.py::test_verify_runs_each_scenario`.
- **R16.2 — what the runner does not run is named, not counted as failing.** GIVEN the steps `R2.3` unchecked with
  its test not written, `R2.4` with a `live M1` reference whose row exists, `R2.5` with a `conf` reference and a
  free-text step · WHEN `spec verify A9.1` runs · THEN R2.3 is `open`, R2.4 `not run` naming `M1` as measured, R2.5
  `not run` naming the conformance corpus, the free-text step `not run`, nothing is handed to the runner for them,
  and the exit is 0. Test: `unit meta/tests/test_spec_verify.py::test_verify_names_what_is_not_run`.
- **R16.3 — a checked step without its test, or a runner that cannot start, fails.** GIVEN a checked step whose
  test is missing, or a record whose runner names a program that is not there · WHEN `spec verify A9.1` runs ·
  THEN the step is `missing` with the check's reason, or `fail` naming the runner, and the exit is 1; a record with
  no `[test].runner` exits 2, its fix naming the key. Test: `unit meta/tests/test_spec_verify.py::test_verify_fails_without_test_or_runner`.
- **R16.4 — the two implementations answer alike.** Test: `conf meta/conformance/scenarios/tools/spec-verify.toml`.
- **R16.5 — a run leaves no process behind.** GIVEN a runner that starts a background child, then either hangs
  past the time limit, exits at once or is interrupted (Ctrl-C) · WHEN the run ends · THEN the child is gone too, on
  POSIX (Windows stops the runner only). Test: `unit meta/tests/test_spec_verify.py::test_verify_timeout_stops_the_whole_run`, `unit
  meta/tests/test_spec_verify.py::test_verify_run_leaves_no_child`, `unit
  meta/tests/test_spec_verify.py::test_verify_interrupt_stops_the_whole_run`.

| Athlos | Requirements |
|---|---|
| A89.1 the check, shipped, with its twin and its registration | R1–R5 |
| A89.2 the carriers: the pipeline, the roles, the skill, `show`, `land <athlos>`, `park`'s gate (after A89.1) | R6, R8.7 |
| A89.3 the home, the delta file and the trace: the move to `docs/specs/`, the delta rules, the ground, `show --test` (after A89.1) | R7, R8.1–R8.6, R9 |
| A89.4 the change between branches: `pack`, the landing order, the drift of landed tests, the ground's stage, the ground kept at landing, the delta named by its athlos (after A89.2) | R8.8, R10–R14 |
| A89.5 the short name: in every heading, checked at every reference, printed by the tools; akmon's requirements named (after A89.2, A89.3) | R15 |
| A89.6 `spec verify`: the tests of an athlos's scenarios run through the project's runner (after A89.5) | R16 |
