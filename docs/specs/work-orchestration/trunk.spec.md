# Specification — the trunk run

> **Stage: accepted.** Design: [the track](../../design/work-orchestration/README.md) § The trunk — the track's acceptance condition at its
> coarsest scale. Notation: [ADR 0023/D08](../../adr/0023-project-documents-layout.md). Every scenario is a live
> run, recorded as a measurement row when it is done.

### R1-stage-from-brief — One stage runs on another harness and model, from a brief · ADDED (ADR 0034/D09) · A83.2

From an orchestrating session, a brief SHALL start one read-only stage on another harness and model through B1's
launch layer.

- **R1.1 — a read-only stage on `pi:<model>@high`.** GIVEN the head's checkpoint and a brief whose accept-when is
  a list of scenario ids · WHEN the stage is launched · THEN it runs read-only and returns. Test: `live M<n>`.
- **R1.2 — the same stage on `codex:sol`.** Test: `live M<n>`.

### R2-checkpoint-and-report — Each stage leaves its checkpoint and its report · ADDED (D-TRUNK-OUTPUT (a): the launch layer writes them from the read-only stage's block) · A83.2

- **R2.1 — the stage's checkpoint, written by the launch layer from the stage's block, names the head's as its
  parent.** Test: `live M<n>`.
- **R2.2 — the report returns every accept-when id with its status and its test output.** Test: `live M<n>`.

### R3-evaluation-row — The evaluation row is appended · ADDED (ADR 0034/D11) · A83.2

- **R3.1 — one row per call, naming the harness, the model and the dispatch.** Test: `live M<n>`.

### R4-rollup-lists-session — The roll-up lists the session · ADDED (ADR 0034/D15) · A83.2

- **R4.1 — the ergon's roll-up shows the stage's session, its harness, its model, where it worked and what it
  changed.** Test: `live M<n>`.

| Athlos | Requirements |
|---|---|
| A83.2 the trunk run (after A89.1, A85.2, A86.1, A50.1) | R1–R4 |
