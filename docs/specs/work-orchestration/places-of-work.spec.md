# Specification — B9 places of work

> **Stage: accepted.** Design: [places-of-work](../../design/work-orchestration/places-of-work.md).
> Notation: [ADR 0023/D08](../../adr/0023-project-documents-layout.md) — `R<n>` SHALL, scenarios
> GIVEN / WHEN / THEN, each with its test (`unit`, `twin`, `conf`, `live`).

### R1-one-writer-per-tree — A tree has one live lease · ADDED (ADR 0029/D13) · A98.1

Taking a lease SHALL be refused while another live lease names the same tree, the main checkout included.

- **R1.1 — a held tree is refused.** GIVEN session A holds athlos 1 in the main checkout · WHEN session B takes athlos 2 there ·
  THEN it is refused, naming A and the worktree to make.
  Test: `unit meta/tests/test_park.py::test_a_held_tree_is_refused` (not yet written); `twin`.
- **R1.2 — two worktrees are two trees.** GIVEN A holds athlos 1 in one worktree · WHEN B takes athlos 2 in another · THEN it is
  taken.
  Test: `unit meta/tests/test_park.py::test_two_worktrees_two_writers` (not yet written); `twin`.
- **R1.3 — unclaimed changes are not free.** GIVEN the main checkout with an uncommitted change and no lease · WHEN a session takes
  it · THEN it is refused, naming the path; with `--own-changes` it is taken.
  Test: `unit meta/tests/test_park.py::test_unclaimed_changes_refuse_the_tree` (not yet written); `twin`.
- **R1.4 — a tree without an athlos.** GIVEN no ergon · WHEN `park hold --tree` runs · THEN the tree is held, and R1.1 holds for it.
  Test: `unit meta/tests/test_park.py::test_a_tree_is_held_alone` (not yet written); `twin`.

### R2-one-writer-current-tree — One writer may be sent to the current tree · ADDED (ADR 0029/D13; replaces the job worktree that the test of launch-and-routing R13.3 asks for) · A98.1

`route send --writes` SHALL accept any tree of the project that the sender holds, and no other.

- **R2.1 — the main checkout.** GIVEN the sender holds the main checkout · WHEN a brief that writes is sent for it · THEN it is sent.
  Test: `unit meta/tests/test_route.py::test_a_writer_in_the_current_tree` (not yet written); `twin`.
- **R2.2 — not held.** GIVEN a tree held by nobody or by another session · WHEN the brief is sent · THEN it is refused, naming the
  lease to take.
  Test: `unit meta/tests/test_route.py::test_a_tree_the_sender_does_not_hold` (not yet written); `twin`.
- **R2.3 — headless stays in a worktree.** GIVEN the sender holds the main checkout · WHEN a headless launch that writes is asked
  for · THEN it is refused as before.
  Test: `unit meta/tests/test_launch.py::test_headless_write_still_needs_a_worktree` (not yet written); `twin`.

### R3-brief-inside — A brief sends nobody outside the project · ADDED (ADR 0029/D13) · A98.1

The brief check SHALL refuse a Scope that names a path outside the project and its worktrees.

- **R3.1 — an outside path.** GIVEN a Scope with `~/.tmp/x`, `/tmp/x` or a sibling folder · WHEN the brief is checked · THEN it is
  refused, naming the path and `.tmp/`.
  Test: `unit meta/tests/test_brief_report.py::test_a_scope_outside_the_project` (not yet written); `twin`.
- **R3.2 — the ergon from a worktree.** GIVEN a brief for a linked worktree whose checkpoint is in the main checkout's ergon ·
  WHEN it is checked · THEN it passes.
  Test: `unit meta/tests/test_brief_report.py::test_the_main_checkout_is_inside` (not yet written); `twin`.

### R4-outside-write-denied — A write outside the project is denied with the place to use · ADDED (ADR 0029/D13) · A98.2

Before a write or an edit tool runs, the guard SHALL deny a target outside the project that no list allows.

- **R4.1 — denied with a place.** GIVEN a write to `~/.tmp/x.sh` · WHEN the hook runs · THEN it denies, naming `.tmp/` of the tree
  and the setting.
  Test: `unit meta/tests/test_write_guard.py::test_an_outside_write_is_denied` (not yet written); `twin`.
- **R4.2 — the trees of the project pass.** GIVEN a target in the main checkout, or in any linked worktree of it · THEN it passes.
  Test: `unit meta/tests/test_write_guard.py::test_the_projects_trees_pass` (not yet written); `twin`.
- **R4.3 — a link that leads out.** GIVEN `.tmp/out` linked to a folder outside · WHEN a file is written through it · THEN it is
  denied.
  Test: `unit meta/tests/test_write_guard.py::test_a_link_that_leads_out` (not yet written); `twin`.
- **R4.4 — an allowed folder.** GIVEN the folder in `[write] outside`, or one of the harness's own · THEN it passes.
  Test: `unit meta/tests/test_write_guard.py::test_an_allowed_folder_passes` (not yet written); `twin`.
- **R4.5 — the event comes before the question.** Test: `live` — Claude Code, Codex and Qwen Code, one interactive session
  each: a write outside is denied by the hook and the session goes on by itself (not yet run).

| Athlos | Requirements |
|---|---|
| A98.1 the lease of a tree, the writer in the current tree, the brief check, the text | R1, R2, R3 |
| A98.2 the guard and its adapters | R4 |
