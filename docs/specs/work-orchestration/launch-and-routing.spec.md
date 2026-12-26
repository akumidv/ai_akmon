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

### R9-measured-channel — A channel is offered only where it was measured · ADDED (ADR 0034/D22) · A85.3

A channel SHALL be a rung of the ladder only when its data row names a `MEASUREMENTS.md` row for the peer's harness;
elsewhere delivery SHALL take the next rung and state the gap.

- **R9.1 — an unmeasured harness falls back.** GIVEN a peer whose harness has no measured native or wrapper channel ·
  WHEN work is sent · THEN the next rung it has carries it and the output names the gap.
  Test: `unit meta/tests/test_route.py::test_unmeasured_messaging_falls_back`; `twin`.
- **R9.2 — the probe.** Test: `live M265`, `live M268` — Claude Code, Codex, Qwen Code: one brief delivered, the answer file read.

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

### R11-channel-ladder — Delivery goes down the ladder to a manual send · ADDED (ADR 0034/D22) · A85.3

Delivery SHALL try the peer's channels in the ladder's order and SHALL always end at the manual send.

- **R11.1 — an unavailable channel is skipped.** GIVEN a peer with the wrapper and the inbox, and no wrapper program ·
  WHEN work is sent · THEN the inbox carries it and the record holds both results.
  Test: `unit meta/tests/test_delivery.py::test_an_unavailable_channel_is_skipped`; `twin`.
- **R11.2 — no acknowledgement moves one rung down.** GIVEN an assignment sent through the wrapper, not acknowledged
  within the bound · WHEN it is sent again · THEN the next rung carries the same id and incarnation.
  Test: `unit meta/tests/test_route.py::test_no_ack_moves_one_rung_down`; `twin`.
- **R11.3 — the manual send is always there.** GIVEN a peer with no other channel · WHEN work is sent · THEN the whole
  line is printed for the developer and the result is `handed`.
  Test: `unit meta/tests/test_delivery.py::test_the_manual_send_is_the_floor`; `twin`.
- **R11.4 — a busy or unknown peer is not typed into.** GIVEN a wrapper that reports the peer as busy, silent or
  blocked · WHEN work is sent · THEN nothing is typed, the result is `deferred`, and no force or key option is used.
  Test: `unit meta/tests/test_delivery.py::test_a_busy_peer_is_deferred`; `twin`.
- **R11.5 — a native message is handed to the agent.** GIVEN a Claude Code peer with a name · WHEN a Claude Code session
  sends work · THEN the name and the exact message are printed, and only `route sent` records the send.
  Test: `unit meta/tests/test_route.py::test_a_native_message_is_handed_to_the_agent`; `twin`.

### R12-assignment-files — The files decide an assignment's state · ADDED (ADR 0034/D22) · A85.3

An assignment's state SHALL be computed from its record and its report, never from a channel's signal.

- **R12.1 — no acknowledgement is unknown.** GIVEN a sent assignment past its bound with no report · WHEN its state is
  read · THEN it is `unknown`. Test: `unit meta/tests/test_route.py::test_no_ack_is_unknown`; `twin`.
- **R12.2 — another id closes nothing.** GIVEN a report whose lines name another id or incarnation · WHEN the state is
  read · THEN the assignment stays as it was and the report is named.
  Test: `unit meta/tests/test_route.py::test_another_id_closes_nothing`; `twin`.
- **R12.3 — done without a report is not done.** GIVEN a wrapper that says the turn ended and no closing line · WHEN the
  state is read · THEN it is not `reported`.
  Test: `unit meta/tests/test_route.py::test_a_finished_turn_is_not_a_report`; `twin`.
- **R12.4 — a cut report is not ready.** GIVEN an acknowledged report with no closing line · WHEN the state is read ·
  THEN it is `working`. Test: `unit meta/tests/test_route.py::test_a_cut_report_is_working`; `twin`.

### R13-one-writer — One assignment has one writer · ADDED (ADR 0034/D22) · A85.3

A repeated send SHALL keep the id, the incarnation and the peer; another peer SHALL take the work only after a release.

- **R13.1 — an acknowledged assignment is not sent again.** GIVEN state `working` · WHEN it is sent · THEN it is refused.
  Test: `unit meta/tests/test_route.py::test_a_started_assignment_is_not_sent_again`; `twin`.
- **R13.2 — another peer needs a release.** GIVEN an `unknown` assignment · WHEN it is sent to another peer · THEN it is
  refused; after `route release` it goes with the next incarnation.
  Test: `unit meta/tests/test_route.py::test_another_peer_needs_a_release`; `twin`.
- **R13.3 — work that writes holds its lease.** GIVEN a brief that writes and a worktree with no live lease · WHEN it is
  sent · THEN it is refused, naming the lease to take.
  Test: `unit meta/tests/test_route.py::test_work_that_writes_holds_its_lease`; `twin`.

### R14-enrolled-peer — Work goes only to an enrolled peer · ADDED (ADR 0034/D22) · A85.3

Control SHALL send only to a peer the developer enrolled, resolving its endpoint itself.

- **R14.1 — a stranger is refused.** GIVEN no such peer · WHEN work is sent · THEN nothing is delivered and the enrolment
  command is printed. Test: `unit meta/tests/test_route.py::test_a_stranger_is_refused`; `twin`.
- **R14.2 — a changed session is refused.** GIVEN a peer whose terminal now runs another program or folder · WHEN work is
  sent · THEN nothing is delivered. Test: `unit meta/tests/test_route.py::test_a_changed_session_is_refused`; `twin`.
- **R14.3 — the controlling style asks each time.** GIVEN the style is `controlling` · WHEN work is sent without
  `--confirmed` · THEN the peer, the brief and the channel are printed and nothing is sent.
  Test: `unit meta/tests/test_route.py::test_controlling_asks_before_a_live_send`; `twin`.
- **R14.4 — a session started for the work.** GIVEN `route open` and a session that stops at a dialog · WHEN it is
  started · THEN it is enrolled, its terminal is named for the developer, and no key is sent to it.
  Test: `unit meta/tests/test_route.py::test_an_opened_session_is_left_at_its_dialog`; `twin`.

### R15-bounded-acceptance — A result is accepted by the head, in bounded rounds · ADDED (ADR 0034/D22) · A85.3

Acceptance SHALL need a ready report that passes B2's contract; remarks SHALL open a numbered round, two at most.

- **R15.1 — accepted.** GIVEN a ready report · WHEN it is accepted · THEN the assignment closes, one evaluation row with
  the target kind `live-session` is appended, and nothing is committed.
  Test: `unit meta/tests/test_route.py::test_acceptance_closes_and_writes_one_row`; `twin`.
- **R15.2 — returned.** GIVEN remarks · WHEN the report is returned · THEN a numbered remarks file is written beside the
  brief, the next incarnation is sent, and a third return is refused.
  Test: `unit meta/tests/test_route.py::test_remarks_open_two_rounds_at_most`; `twin`.

### R16-standing-card — A peer's card reaches it with every assignment · ADDED (ADR 0034/D23) · A85.6

When a peer has a card, the sent line SHALL name it beside the brief on every channel; a card past its bound SHALL be
refused before anything is sent.

- **R16.1 — named.** GIVEN a peer with a card · WHEN work is sent, or returned · THEN the line names the card's path;
  with no card the line is unchanged.
  Test: `unit meta/tests/test_route.py::test_the_line_names_the_card` (not yet written); `twin`.
- **R16.2 — bounded.** GIVEN a card of 41 lines · WHEN work is sent · THEN it is refused, naming the bound.
  Test: `unit meta/tests/test_route.py::test_a_long_card_is_refused` (not yet written); `twin`.

### R17-context-care — The context is cared for between assignments only · ADDED (ADR 0034/D23) · A85.6

The advice SHALL follow the design's table from the fill the harness recorded, and no act SHALL touch a peer with an
open assignment.

- **R17.1 — the advice.** GIVEN a fill under and past the threshold, and the next brief in the same and in another
  ergon · WHEN `route care` runs · THEN it answers go on, compact, clear, clear, with the fill, and changes nothing.
  Test: `unit meta/tests/test_route.py::test_care_follows_the_table` (not yet written); `twin`.
- **R17.2 — an unknown fill.** GIVEN no record that holds the last assignment's id · WHEN `route care` runs for the same
  ergon · THEN the fill reads `unknown` and no compaction is advised.
  Test: `unit meta/tests/test_route.py::test_an_unknown_fill_advises_nothing` (not yet written); `twin`.
- **R17.3 — never during work.** GIVEN an open assignment, or a busy or blocked peer · WHEN `route compact` or `route
  clear` runs · THEN nothing is typed.
  Test: `unit meta/tests/test_route.py::test_no_care_during_an_assignment` (not yet written); `twin`.
- **R17.4 — clearing needs the developer.** GIVEN any style · WHEN `route clear` runs without `--confirmed` · THEN
  nothing is typed and the consent it needs is named.
  Test: `unit meta/tests/test_route.py::test_clear_needs_consent` (not yet written); `twin`.
- **R17.5 — an unprobed harness.** GIVEN a peer whose harness has no probed command · WHEN `route compact` runs · THEN
  the command is printed for the developer, the result is `handed`, and nothing is typed.
  Test: `unit meta/tests/test_route.py::test_an_unprobed_harness_is_handed` (not yet written); `twin`.
- **R17.6 — live.** Test: `live` — Claude Code and Qwen Code: compacted and cleared through `route`, then a brief carried
  out by the same enrolment (not yet run; the terminal commands themselves: M271).

### R18-developers-word — The developer's word in the session reaches the head · ADDED (ADR 0034/D23) · A85.6

The report of a dependent session SHALL carry what the developer told it, and control SHALL ask before an act when the
developer may have written there.

- **R18.1 — perhaps written.** GIVEN a turn count above the one kept at acceptance, or none · WHEN `route compact` runs
  without `--confirmed` · THEN nothing is typed and the reason is named.
  Test: `unit meta/tests/test_route.py::test_a_foreign_turn_asks_first` (not yet written); `twin`.
- **R18.2 — the line is required.** GIVEN a ready report with no `From the developer:` line · WHEN it is accepted · THEN
  it is refused, naming the line; with `none` or an instruction it is accepted and the instruction is printed.
  Test: `unit meta/tests/test_route.py::test_the_report_says_what_the_developer_said` (not yet written); `twin`.

Registration (every new tool is listed in `src/akmon/cli.json`, `tools/README.md`, `package.json`
`exports`, the self-CI fixture and the pairing table) is carried by every athlos of this block, as the
track's [README](../../design/work-orchestration/README.md) § Registration states.

| Athlos | Requirements |
|---|---|
| A85.1 the launch layer and the dispatch | R1, R3, R4, R5.1–R5.2 |
| A85.2 the launch, the report and the evaluation row | R2, R6, R8, R10.1, R10.2, R10.4, R10.5 |
| A85.3 targets by style, control and delivery for live sessions | R7, R9, R11, R12, R13, R14, R15 |
| A85.6 the dependent session: card, context care, the developer's word | R16, R17, R18 |
| A85.4 outcome rows and their label sources | R10.3 |
| A85.5 `auto` through the decision point (after A88.2, metis's rule answers) | R5.3 |
