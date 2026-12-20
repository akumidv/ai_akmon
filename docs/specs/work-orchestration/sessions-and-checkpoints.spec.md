# Specification — B2 sessions and checkpoints

> **Stage: accepted.** Design: [sessions-and-checkpoints](../../design/work-orchestration/sessions-and-checkpoints.md).
> Notation: [ADR 0023/D08](../../adr/0023-project-documents-layout.md) — `R<n>` SHALL, scenarios
> GIVEN / WHEN / THEN, each with its test (`unit`, `twin`, `conf`, `live`).

### R1-checkpoint-by-session — A checkpoint is keyed by session and readable without a model · ADDED (D-B2-HOME (b)) · A86.1

A session's checkpoint SHALL be one live file in the work layer — `<dev root>/.ergon/<ergon>/sessions/<session>.md`
when the session holds a unit, `<dev root>/.ergon/sessions/<session>.md` when it holds none — resolved through the
main checkout, with a machine header the park note's parser reads and a body of the five sections only.

- **R1.1 — written from a job worktree, read from the main checkout.**
  GIVEN a session in `.worktrees/X.1` holding athlos X.1 · WHEN it writes its checkpoint · THEN the file is
  the main checkout's `<dev root>/.ergon/X-<name>/sessions/<session>.md` and `checkpoint read <session>` from the
  main checkout returns its header.
  Test: `unit meta/tests/test_checkpoint.py::test_written_through_main_checkout`; `twin`.
- **R1.2 — a header field the format does not know is refused.** Test: `unit meta/tests/test_checkpoint.py::test_unknown_field_refused`.
- **R1.3 — no git fact and no date is stored.**
  GIVEN a checkpoint with a `changed:` or a date field · WHEN it is written · THEN it is refused,
  naming the field.
  Test: `unit meta/tests/test_checkpoint.py::test_git_facts_and_dates_refused`.
- **R1.4 — the body is capped.** GIVEN a body of 80 lines · WHEN written · THEN refused, naming the sections over the cap. Test: `unit meta/tests/test_checkpoint.py::test_size_cap`.
- **R1.5 — ad-hoc work has a checkpoint.** GIVEN a session holding no unit · WHEN it writes · THEN the file is `.ergon/sessions/<session>.md` with `unit: —`, and `park list` does not show that folder. Test: `unit meta/tests/test_checkpoint.py::test_no_unit`.
- **R1.6 — the checkpoint moves with the unit.** GIVEN session S live in ergon A · WHEN it takes a unit of ergon B · THEN A's file has `state: moved` and `next:` B's path, B's file has `parent:` A's path, and only B's is live. Test: `unit meta/tests/test_checkpoint.py::test_move_between_ergons`; `twin`.
- **R1.7 — one live file per session.** GIVEN a live file for S · WHEN a second live one is written elsewhere without a move · THEN it is refused. Test: `unit meta/tests/test_checkpoint.py::test_one_live_file`.
- **R1.8 — rows are not in the work layer.** GIVEN a checkpoint written · THEN nothing under `.local/` changes. Test: `unit meta/tests/test_checkpoint.py::test_rows_stay_local`.

### R2-one-writer — One writer · ADDED (D-A86-WRITER (a)) · A86.1

- **R2.1.** GIVEN session B · WHEN it writes session A's checkpoint · THEN it is refused. Test: `unit meta/tests/test_checkpoint.py::test_one_writer`; `twin`.

### R3-survives-compaction — The checkpoint comes back after a compaction · ADDED (ADR 0034/D14) · A86.2

- **R3.1 — the digest.**
  GIVEN a checkpoint for session S with `state: working` and two open codes · WHEN `SessionStart`
  fires with `source: compact` for S · THEN the hook finds the live file by one glob and the injected text carries `unit`, `state`, `next` and both
  codes, in at most 30 lines.
  Test: `unit meta/tests/test_session_start_checkpoint.py::test_digest_on_compact`; `conf meta/conformance/scenarios/cli/session-start-checkpoint-compact.toml`.
- **R3.2 — no checkpoint, no text.** Test: `unit meta/tests/test_session_start_checkpoint.py::test_no_checkpoint_no_text`.
- **R3.3 — live, per harness.** Test: `live` — Claude Code and Codex: compact a session that has a checkpoint; the digest is in the transcript after compaction.

### R4-write-before-limit — The session is told to write before the context runs out · ADDED (D-B2-PRECOMPACT (a)) · A86.2

- **R4.1.** GIVEN a fill reading over the threshold and no checkpoint written since · WHEN the next prompt arrives · THEN one reminder line is injected, once. Test: `unit meta/tests/test_checkpoint_reminder.py::test_once_at_threshold`.
- **R4.2 — a pre-compaction event is used only where probed.** Test: `live` — one `MEASUREMENTS.md` row per harness.

### R5-continues-from-chain — A new session continues from the chain · ADDED (ADR 0034/D14) · A86.1

- **R5.1.** GIVEN session A's checkpoint · WHEN `checkpoint continue A` runs in a new session B · THEN it prints A's Continue prompt and B's checkpoint has `parent: A`. Test: `unit meta/tests/test_checkpoint.py::test_continue_links_parent`; `twin`.

### R6-handover-checkpoint-report — A hand-over is a checkpoint and a report, for every target · ADDED (ADR 0034/D12) · A86.3

- **R6.1 — developer-started session.** GIVEN `--to claude:opus` · WHEN hand-over runs · THEN the Continue prompt is printed and nothing is launched. Test: `unit meta/tests/test_checkpoint_handover.py::test_print_for_developer`.
- **R6.2 — headless carrier.** GIVEN `--to pi:<model>@high` · WHEN hand-over runs · THEN B1's launch layer receives the Continue prompt as the brief (launch faked). Test: `unit meta/tests/test_checkpoint_handover.py::test_headless_uses_launch_layer`.
- **R6.3 — the trunk, live.** GIVEN an orchestrating Claude Code session · WHEN it hands one read-only stage to `pi:<model>@high` · THEN the stage's checkpoint exists with `parent:` the orchestrator, its report exists, and B3's roll-up lists it. Test: `live`.
- **R6.4 — live session.** GIVEN a harness without a measured messaging row · WHEN `--to` names a live session · THEN it falls back to printing, stating the gap. Test: `unit meta/tests/test_checkpoint_handover.py::test_unmeasured_live_falls_back`.

### R7-brief-report-contracts — The brief and the report follow their contracts · ADDED (D-BRIEF-SHAPE (a)) · A86.1

- **R7.1 — a brief missing a section is refused** (Goal, Sources, Scope with its checkpoint path, Out of scope, Working shape, Decided, Open, Do, Done when, Report). Test: `unit meta/tests/test_brief_report.py::test_brief_sections`.
- **R7.2 — a report missing the accept-when table or the routes of its findings is refused.** Test: `unit meta/tests/test_brief_report.py::test_report_sections`.
- **R7.3 — an Open item without its default is refused.** GIVEN `D-X: which format — the owner` with no "until
  answered" part · THEN the brief is refused, naming `D-X` and the missing part. Test: `unit meta/tests/test_brief_report.py::test_open_needs_default`.
- **R7.4 — a source without its status or pin, or whose path does not exist, is refused.** Test: `unit meta/tests/test_brief_report.py::test_sources_resolve`.
- **R7.5 — a gate in Done when without its expected result is refused.** GIVEN `uv run pytest` alone · THEN refused;
  `uv run pytest -q → exit 0` passes. Test: `unit meta/tests/test_brief_report.py::test_done_when_expected`.

| Athlos | Requirements |
|---|---|
| A86.1 the checkpoint, the brief and the report | R1, R2, R5, R7 |
| A86.2 the return after compaction | R3, R4 |
| A86.3 the hand-over | R6 |
