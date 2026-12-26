# Specification — B1 launch and routing

> **Stage: accepted.** Design: [launch-and-routing](../../design/work-orchestration/launch-and-routing.md).
> Notation: [ADR 0023/D08](../../adr/0023-project-documents-layout.md) — `R<n>` SHALL, scenarios
> GIVEN / WHEN / THEN, each with its test (`unit`, `twin`, `conf`, `live`).

### R1-one-launch-layer — One launch layer owns the carrier, the model and the effort · ADDED (D-A83-MERGE (a)) · A85.1

Every process that starts another carrier SHALL resolve its target through one layer: the provider
row with its local overlay, the `carrier:model@effort` grammar, alias and `default` resolution, the
effort check, and the carrier's argv.

- **R1.1 — the dispatch and the second opinion agree on a bad effort.**
  GIVEN carrier `codex` declares the levels `low … max` · WHEN `dispatch select --mode explicit
  --explicit codex:sol@bogus` and `second_opinion --provider codex:sol@bogus --dry-run` run · THEN
  both refuse with exit 2 and the same reason line.
  Test: `conf meta/conformance/scenarios/tools/dispatch-explicit-bad-effort.toml`; `unit meta/tests/test_dispatch.py::test_explicit_effort_refused_like_second_opinion`; `twin`.
- **R1.2 — `default` pins no model.**
  GIVEN the target `codex:default@high` · WHEN the dispatch selects it · THEN it is accepted, the
  model is unpinned and only the effort flag is sent.
  Test: `unit meta/tests/test_dispatch.py::test_default_token_accepted`; `twin`.
- **R1.3 — a model from the local overlay resolves.**
  GIVEN the local overlay adds a model to carrier `pi` · WHEN `pi:<that model>@high` is selected ·
  THEN it is accepted and the argv carries the model and the thinking flag.
  Test: `unit meta/tests/test_dispatch.py::test_local_overlay_model_resolves`.
- **R1.4 — one argv for one target.**
  GIVEN any declared target · WHEN the dispatch's dry run and the second opinion's dry run build the
  command · THEN the argv is byte-identical apart from the prompt.
  Test: `unit meta/tests/test_launch.py::test_same_argv_for_both_consumers`; `twin`.
- **R1.5 — no second copy of the grammar.**
  GIVEN the source tree · WHEN it is searched for a parser of `carrier:model@effort` · THEN only
  `common/model_ref` defines one (and its JavaScript twin), and the launch layer and verify import it.
  Test: `unit meta/tests/test_launch.py::test_grammar_has_one_owner`.

### R2-write-in-worktree — A write-capable launch runs only in a job worktree · ADDED (ADR 0034/D09) · A85.2

A launch whose mode may write SHALL run only inside a job worktree under its athlos lease, with the
actor's access matrix carried to it.

- **R2.1 — refused on the main checkout.**
  GIVEN the current directory is the main checkout · WHEN a write-capable launch is requested ·
  THEN it is refused with exit 2, naming the worktree it needs.
  Test: `unit meta/tests/test_launch.py::test_write_launch_refused_outside_worktree`; `twin`.
- **R2.2 — a carrier that cannot be fenced is offered read-only.**
  GIVEN a carrier whose row declares no write fence · WHEN a write-capable launch names it · THEN
  the refusal says it is offered read-only and why.
  Test: `unit meta/tests/test_launch.py::test_unfenced_carrier_read_only`.

### R3-validated-dispatch — A dispatch names a validated target for an operation · ADDED (ADR 0034/D01) · A85.1

A dispatch SHALL be declared as data, addressable by id, layered shipped → project → local, and its
target SHALL be validated by the launch layer when it is read.

- **R3.1 — listed with its constraints; the local layer wins.** Test: `conf meta/conformance/scenarios/tools/dispatch-list.toml` (exists); `unit meta/tests/test_dispatch.py::test_the_shipped_declarations_are_listed_with_their_constraints` (exists).
- **R3.2 — an unknown id is refused in one line naming the fitting dispatches.** Test: `conf meta/conformance/scenarios/tools/dispatch-unknown-id.toml` (exists).
- **R3.3 — a declared target the launch layer refuses makes the entry invalid.**
  GIVEN a project dispatch declares `codex:sol@bogus` · WHEN the dispatches are listed · THEN the
  entry is reported invalid with the layer and the reason, and is never selectable.
  Test: `unit meta/tests/test_dispatch.py::test_invalid_declared_target_reported`; `twin`.

### R4-off-changes-nothing — The mode `off` changes nothing · MODIFIED (ADR 0004: the binding decides the rung) · A85.1

With the mode `off`, the binding SHALL decide the rung, the carrier SHALL be the session's own, and
no dispatch file SHALL be read and no row written.

- **R4.1.** Test: `unit meta/tests/test_dispatch.py::test_the_mode_off_leaves_the_carrier_to_the_session` (exists); `twin` (exists).

### R5-auto-only-narrows — `auto` only narrows; a stale fact is a typed no-route · ADDED (ADR 0034/D21) · A85.1

- **R5.1 — no eligible dispatch.** Test: `conf meta/conformance/scenarios/tools/dispatch-auto-no-route.toml` (exists).
- **R5.2 — a stale case-set hash makes a dispatch ineligible, naming the hash.** Test: `unit meta/tests/test_dispatch.py::test_a_stale_row_leaves_the_dispatch_ineligible` (exists).
- **R5.3 — `auto` asks the decision point `route.dispatch`, whose rule is the declared order.**
  GIVEN `route.dispatch` has no parameters · WHEN `auto` ranks two eligible dispatches · THEN the
  declared order wins and the ask is journalled.
  Test: `unit meta/tests/test_dispatch.py::test_auto_uses_route_point_rule` (not yet written). · A85.5

### R6-substitution-disclosed — A substitution is disclosed · ADDED (ADR 0034/D21) · A85.2

A launch on a carrier other than the session's own SHALL print one line naming the carrier, the
model that served and the reason; the session's own carrier SHALL print none.

- **R6.1.** Test: `conf meta/conformance/scenarios/cli/dispatch-substitution-notice.toml`; `unit meta/tests/test_launch.py::test_substitution_notice`.

### R7-style-permitted-target — A work item reaches a target permitted by the style · ADDED (ADR 0031/D06) · A85.3

The router SHALL send a work item only to a target the active style permits (design §3.3); a target
the style reserves to the developer SHALL produce a recommendation and wait for the developer's
confirmation.

- **R7.1 — controlling style, headless carrier.**
  GIVEN the style is `controlling` · WHEN the agent routes a stage to a headless carrier · THEN
  nothing is launched; the brief and the command are printed and the round record reads `draft`.
  Test: `unit meta/tests/test_route.py::test_controlling_recommends_headless`; `twin`.
- **R7.2 — autonomous actor, live session.**
  GIVEN the actor is `autonomous` · WHEN a live session is named as the target · THEN it is refused,
  naming the style rule.
  Test: `unit meta/tests/test_route.py::test_autonomous_no_live_session`.
- **R7.3 — delegating style, headless carrier.**
  GIVEN the style is `delegating` and a dispatch is selected · WHEN the work item is routed · THEN
  the launch runs and the lease of the athlos is held for its duration.
  Test: `unit meta/tests/test_route.py::test_delegating_launches_under_lease` (launch faked).

### R8-answer-as-file — Every answer returns as a file · ADDED (D-TRUNK-OUTPUT (a)) · A85.2

The answer of every target SHALL land as a file the orchestrator reads — the carrier's report, or
`answers/<session>.md` under the round record — and SHALL be named by the call's `call_id`.

- **R8.1 — headless report.** Test: `unit meta/tests/test_launch.py::test_report_written_and_named` (carrier faked).
- **R8.2 — a read-only stage's block becomes its report and checkpoint.** GIVEN a faked read-only carrier whose
  answer ends with the bounded block · WHEN the launch layer reads it · THEN the report and the checkpoint are
  written, the checkpoint naming the head's as its parent; GIVEN a block with a section missing · THEN a typed
  error names it and the raw answer is kept. Test: `unit meta/tests/test_launch.py::test_read_only_block_written`.

The live run of the trunk is [trunk.spec](trunk.spec.md) R1–R4, athlos A83.2, which comes after this one.

### R9-measured-messaging — Live-session messaging is used only where measured · ADDED (ADR 0034/D12) · A85.3

A live-session target SHALL be offered only for a harness whose session-messaging carrier has a
`MEASUREMENTS.md` row on the version in use; elsewhere the router SHALL fall back to the printed
prompt and state the gap. A hand-over to a live session SHALL carry the checkpoint of
[B2](../../design/work-orchestration/sessions-and-checkpoints.md) and SHALL return a report ([ADR 0034/D12](../../adr/0034-work-orchestration.md#d12--live-session-messaging-is-a-measured-carrier-a-hand-over-is-a-checkpoint-and-a-report)).

- **R9.1 — unmeasured harness falls back.** Test: `unit meta/tests/test_route.py::test_unmeasured_messaging_falls_back`.
- **R9.2 — the probe.** Test: `live` — Claude Code, Codex, Qwen Code: list sessions, deliver one message, read the answer file.

### R10-one-evaluation-row — One evaluation row per call, outcome rows later · ADDED (ADR 0034/D08) · A85.2, A85.4

Every routed call SHALL append one evaluation row with a `call_id`; its outcome SHALL be a separate
appended row with the same `call_id` and a `label_source`; no row SHALL carry a timestamp; no row
SHALL be rewritten.

- **R10.1 — appended, never rewritten.** Test: `unit meta/tests/test_dispatch_evaluations.py::test_append_only`; `twin`.
- **R10.2 — unconfirmed model reads `unknown`.** Test: `unit meta/tests/test_dispatch_evaluations.py::test_unknown_model`.
- **R10.3 — an outcome joins by `call_id`.**
  GIVEN a call row and, later, a gate outcome row for it · WHEN the rows are read · THEN the call is
  labelled `passed` by `gate`.
  Test: `unit meta/tests/test_dispatch_evaluations.py::test_outcome_joins_by_call_id`; `twin`. · A85.4
- **R10.4 — an interrupted write leaves the previous rows readable.** Test: `unit meta/tests/test_dispatch_evaluations.py::test_torn_tail_ignored`.
- **R10.5 — no timestamp field.** Test: `unit meta/tests/test_dispatch_evaluations.py::test_no_time_fields`.

Registration (every new tool is listed in `src/akmon/cli.json`, `tools/README.md`, `package.json`
`exports`, the self-CI fixture and the pairing table) is carried by every athlos of this block, as the
track's [README](../../design/work-orchestration/README.md) § Registration states.

| Athlos | Requirements |
|---|---|
| A85.1 the launch layer and the dispatch | R1, R3, R4, R5.1–R5.2 |
| A85.2 the launch, the report and the evaluation row | R2, R6, R8, R10.1, R10.2, R10.4, R10.5 |
| A85.3 targets by style and live-session messaging | R7, R9 |
| A85.4 outcome rows and their label sources | R10.3 |
| A85.5 `auto` through the decision point (after A88.2, metis's rule answers) | R5.3 |
