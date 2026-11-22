# Specification — B3 the plan view: the roadmap and the ergon roll-up

> **Stage: accepted.** Design: [plan-view](plan-view.md). Notation:
> [ADR 0023/D08](../../adr/0023-project-documents-layout.md).

### R1 — The roll-up is read by code, with no model · ADDED · A50.1

`roadmap ergon <id>` SHALL build its view only from the park records, the plan, the checkpoints,
the rows and git, and SHALL open no transcript and call no model.

- **R1.1 — one row per athlos, joined.**
  GIVEN an ergon with three athloses — one carried, one working in a dirty worktree, one open — and
  two checkpoints naming two of them · WHEN `roadmap ergon <id> --json` runs · THEN each athlos has its
  state, branch, worktree, session, harness, model, changed paths, carried flag.
  Test: `unit meta/tests/test_roadmap_ergon.py::test_rollup_rows` (a fixture repository); `twin`.
- **R1.2 — no model, no transcript.** GIVEN the transcript directories made unreadable · WHEN the roll-up runs · THEN it succeeds. Test: `unit meta/tests/test_roadmap_ergon.py::test_no_transcript_read`.
- **R1.3 — changed paths come from git.** GIVEN a branch with two commits and one uncommitted file · WHEN the roll-up runs · THEN changed lists three paths. Test: `unit meta/tests/test_roadmap_ergon.py::test_changed_from_git`.
- **R1.4 — carried by content, at the carry commit.** GIVEN a branch whose paths held the same content at a
  commit of the working branch after the fork point, and a later commit of the working branch that changed one
  of them · THEN carried is yes, the carry commit is that commit, even without a merge commit. Test:
  `unit meta/tests/test_roadmap_ergon.py::test_carried_by_content`; `unit meta/tests/test_park.py::test_carried_after_a_later_edit`.
  (MODIFIED (design §3.2: "every path the branch changed holds the same content in the working branch") — the
  comparison moves from the working branch's tip to the carry commit.)
- **R1.5 — fast.** GIVEN 20 athloses and 10 worktrees · WHEN the roll-up runs · THEN it finishes under 2 s on the test machine. Test: `unit meta/tests/test_roadmap_ergon.py::test_runtime_budget`.

### R2 — Overlaps and stale records are named · ADDED · A50.1

- **R2.1 — two live athloses changing one path are flagged with the path.** Test: `unit meta/tests/test_roadmap_ergon.py::test_overlap`.
- **R2.2 — a lease without a checkpoint, a checkpoint without a lease, a worktree no athlos claims, a branch no worktree holds — each is listed.** Test: `unit meta/tests/test_roadmap_ergon.py::test_stale_kinds`.
- **R2.3 — sessions without a unit are listed.** Test: `unit meta/tests/test_roadmap_ergon.py::test_sessions_without_unit`.

### R3 — The records carry one header format · MODIFIED (each record's own format) · A50.1

- **R3.1 — the park note, the athlos file, the checkpoint, the brief and the report parse with one reader.** Test: `unit meta/tests/test_record_header.py::test_one_reader_for_all`; `twin`.
- **R3.2 — rows are JSON lines; a torn last line is ignored.** Test: `unit meta/tests/test_record_header.py::test_jsonl_torn_tail`.

### R4 — The digest is bounded · ADDED · A50.1

- **R4.1.** GIVEN any ergon · WHEN `--digest` is asked · THEN at most 20 lines, the open athloses first. Test: `unit meta/tests/test_roadmap_ergon.py::test_digest_bound`.

### R5 — `roadmap sessions` lists every live checkpoint · ADDED · A50.1

- **R5.1.** GIVEN three checkpoints, one `done` · THEN two are listed with harness, model, unit, worktree, state, next. Test: `unit meta/tests/test_roadmap_sessions.py::test_live_only`.

### R6 — Gather prints the carry, in order, and loses nothing · ADDED · A50.3

- **R6.1 — order by `after`; overlaps refused without an order.** Test: `unit meta/tests/test_roadmap_gather.py::test_order_and_overlap`.
- **R6.2 — the squash commands are printed, nothing is run.** Test: `unit meta/tests/test_roadmap_gather.py::test_prints_only`.
- **R6.3 — a branch is offered for deletion only after the content check and with no live lease.** Test: `unit meta/tests/test_roadmap_gather.py::test_delete_after_content_check`.

### R7 — The roadmap graph and focus line · ADDED (A50's design) · A50.2

- **R7.1 — the graph from the backlog rows; unparsed rows listed.** Test: `unit meta/tests/test_roadmap_graph.py` (cases from roadmap-view §graph).
- **R7.2 — the focus line goal › now › next.** Test: `unit meta/tests/test_roadmap_graph.py::test_focus_line`.

### R8 — `roadmap status` shows the project, with each athlos's specification state · ADDED (D-A50-PROJECT-STATUS) · A50.5

`roadmap status` SHALL print the focus line and every active ergon's roll-up, each athlos with the state of the
scenarios its steps name, counted through the specification check's readers.

- **R8.1 — the spec column counts done, failing and open.** GIVEN an athlos with steps `R1.1` checked and its
  test present, `R1.2` checked and its test missing, `R1.3` unchecked · WHEN `roadmap status --json` runs ·
  THEN its row says 1 done, 1 failing, 1 open and names the specification. Test:
  `unit meta/tests/test_roadmap_status.py::test_spec_column`; `twin`.
- **R8.2 — one parser.** GIVEN the source tree · THEN `tools/roadmap/` imports the specification readers of
  `tools/spec.py` and defines no parser of a step id or a scenario line. Test:
  `unit meta/tests/test_roadmap_status.py::test_reads_specs_through_the_check`.
- **R8.3 — only active ergons, digest bounded.** GIVEN two active ergons and a closed one · WHEN `--digest`
  runs · THEN the closed one is absent and the digest keeps the bound of R4. Test:
  `unit meta/tests/test_roadmap_status.py::test_active_only_bounded`.

### R9 — `roadmap history` draws a lane per job branch · ADDED (D-A50-PROJECT-STATUS) · A50.5

`roadmap history` SHALL draw the working branch's commits and a lane per job branch with its fork point, every
merge of the working branch into it, its carry commit or its open end — computed from git and the park
records, since a squash carry leaves no merge.

- **R9.1 — fork, merge, carry, open.** GIVEN a fixture repository with one branch carried by squash, one that
  merged the working branch before its carry and one open · WHEN `roadmap history --json` runs · THEN each lane
  has its fork commit, its merge commits, its carry commit or `open`, and its athlos. Test:
  `unit meta/tests/test_roadmap_history.py::test_lanes`; `twin`.
- **R9.2 — the owner's view aligns the lanes under the commits.** GIVEN the same fixture · WHEN `roadmap
  history` runs · THEN each lane's markers sit in the columns of their commits. Test:
  `conf meta/conformance/scenarios/tools/roadmap-history.toml`.
- **R9.3 — a branch no athlos claims is still drawn,** labelled with its branch name. Test:
  `unit meta/tests/test_roadmap_history.py::test_unclaimed_branch`.

The live run of the trunk — the stage on the other harness listed by `roadmap ergon` — is [trunk.spec](trunk.spec.md)
R4, athlos A83.2.

| Athlos | Requirements |
|---|---|
| A50.1 the roll-up and the sessions list | R1, R2, R3, R4, R5 |
| A50.2 the graph and the focus line | R7 |
| A50.3 gather | R6 |
| A50.4 the skill that drives it (C154) | — (the skill's own trigger tests) |
| A50.5 the project status and the history (after A50.1, A50.2) | R8, R9 |
