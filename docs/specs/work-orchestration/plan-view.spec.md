# Specification — B3 the plan view: the roadmap and the ergon roll-up

> **Stage: accepted.** Design: [plan-view](../../design/work-orchestration/plan-view.md). Notation:
> [ADR 0023/D08](../../adr/0023-project-documents-layout.md).

### R1-rollup-by-code — The roll-up is read by code, with no model · MODIFIED (D-A50-VERBS: `roadmap ergon <id>` is `roadmap show --ergon <id>`) · A50.1

`roadmap show --ergon <id>` SHALL build its view only from the park records, the plan, the checkpoints,
the rows and git, and SHALL open no transcript and call no model.

- **R1.1 — one row per athlos, joined.**
  GIVEN an ergon with three athloses — one carried, one working in a dirty worktree, one open — and
  two checkpoints naming two of them · WHEN `roadmap show --ergon <id> --json` runs · THEN each athlos has its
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
- **R1.6 — the binding: a live lease, then the branch name, then the record; a disagreement is `stale`.** GIVEN an
  athlos whose record names branch `B1`, a branch `_aitna/<id>-<name>.<n>` of that athlos named `B2`, and no lease ·
  WHEN the roll-up runs · THEN its branch is `B2` and its row is named `stale`; GIVEN a live lease on `B3` · THEN
  the branch is `B3`. Test: `unit meta/tests/test_roadmap_ergon.py::test_binding_priority`; `unit meta/tests/test_park.py::test_athlos_doc_records_no_caller_branch`.

### R2-overlaps-named — Overlaps and stale records are named · ADDED (D-A50-BINDING (a), ADR 0034/D15) · A50.1

- **R2.1 — two live athloses changing one path are flagged with the path.** Test: `unit meta/tests/test_roadmap_ergon.py::test_overlap`.
- **R2.2 — a lease without a checkpoint, a checkpoint without a lease, a worktree no athlos claims, a branch no worktree holds — each is listed.** Test: `unit meta/tests/test_roadmap_ergon.py::test_stale_kinds`.
- **R2.3 — sessions without a unit are listed.** Test: `unit meta/tests/test_roadmap_ergon.py::test_sessions_without_unit`.

### R3-one-header-format — The records carry one header format · MODIFIED (each record's own format) · A50.1

- **R3.1 — the park note, the athlos file, the checkpoint, the brief and the report parse with one reader.** Test: `unit meta/tests/test_record_header.py::test_one_reader_for_all`; `twin`.
- **R3.2 — rows are JSON lines; a torn last line is ignored.** Test: `unit meta/tests/test_record_header.py::test_jsonl_torn_tail`.

### R4-bounded-digest — The digest is bounded · ADDED (D-A50-DIGEST-BOUND (a)) · A50.1

- **R4.1.** GIVEN any ergon · WHEN `--digest` is asked · THEN at most 20 lines, the open athloses first. Test: `unit meta/tests/test_roadmap_ergon.py::test_digest_bound`.

### R5-sessions-lens — `roadmap show --lens sessions` lists every live checkpoint · MODIFIED (D-A50-VERBS: `roadmap sessions` is the `sessions` lens of `show`) · A50.1

- **R5.1.** GIVEN three checkpoints, one `done` · THEN two are listed with harness, model, unit, worktree, state, next. Test: `unit meta/tests/test_roadmap_sessions.py::test_live_only`.

### R6-gather-loses-nothing — Gather prints the carry, in order, and loses nothing · ADDED (ADR 0034/D15) · A50.3

- **R6.1 — order by `after`; overlaps refused without an order.** Test: `unit meta/tests/test_roadmap_gather.py::test_order_and_overlap`.
- **R6.2 — the squash commands are printed, nothing is run.** Test: `unit meta/tests/test_roadmap_gather.py::test_prints_only`.
- **R6.3 — a branch is offered for deletion only after the content check and with no live lease.** Test: `unit meta/tests/test_roadmap_gather.py::test_delete_after_content_check`.

### R7-graph-and-focus — The roadmap graph and focus line · MODIFIED (D-A50-VERBS: the graph is the `trunk` lens of `show`; D-A50-FOCUS-HOME: the focus line is the first text line of `show`) · A50.2

The graph SHALL be drawn by `roadmap show --lens trunk`; the focus line is not a lens and has no verb of its own (plan-view §3.1).

- **R7.1 — the graph from the backlog rows; unparsed rows listed.** Test: `unit meta/tests/test_roadmap_graph.py` (cases from roadmap-view §graph).
- **R7.2 — the first text line of `show` is the focus line goal › now › next.** GIVEN a scope with a goal (`--goal`, or the whole checkout) · WHEN `roadmap show` prints its text · THEN the first line is the focus line goal › now › next, and no `focus` verb exists. Test: `unit meta/tests/test_roadmap_graph.py::test_focus_line`.

### R8-specification-state — The project status shows each athlos's specification state · MODIFIED (D-A50-VERBS: `roadmap status` is the `tree` lens of `show` over the active ergons) · A50.5

`roadmap show --lens tree` over the active ergons SHALL print the focus line and every active ergon's roll-up, each athlos with the state of the
scenarios its steps name, counted through the specification check's readers.

- **R8.1 — the spec column counts done, failing and open.** GIVEN an athlos with steps `R1.1` checked and its
  test present, `R1.2` checked and its test missing, `R1.3` unchecked · WHEN `roadmap show --lens tree --json` runs ·
  THEN its row says 1 done, 1 failing, 1 open and names the specification. Test:
  `unit meta/tests/test_roadmap_status.py::test_spec_column`; `twin`.
- **R8.2 — one parser.** GIVEN the source tree · THEN `tools/roadmap/` imports the specification readers of
  `tools/spec.py` and defines no parser of a step id or a scenario line. Test:
  `unit meta/tests/test_roadmap_status.py::test_reads_specs_through_the_check`.
- **R8.3 — only active ergons, digest bounded.** GIVEN two active ergons and a closed one · WHEN `--digest`
  runs · THEN the closed one is absent and the digest keeps the bound of R4. Test:
  `unit meta/tests/test_roadmap_status.py::test_active_only_bounded`.

### R9-lanes-lens — `roadmap show --lens lanes` draws a lane per job branch · MODIFIED (D-A50-VERBS: `roadmap history` is the `lanes` lens of `show`) · A50.5

`roadmap show --lens lanes` SHALL draw the working branch's commits and a lane per job branch with its fork point, every
merge of the working branch into it, its carry commit or its open end — computed from git and the park
records, since a squash carry leaves no merge.

- **R9.1 — fork, merge, carry, open.** GIVEN a fixture repository with one branch carried by squash, one that
  merged the working branch before its carry and one open · WHEN `roadmap show --lens lanes --json` runs · THEN each lane
  has its fork commit, its merge commits, its carry commit or `open`, and its athlos. Test:
  `unit meta/tests/test_roadmap_history.py::test_lanes`; `twin`.
- **R9.2 — the owner's view aligns the lanes under the commits.** GIVEN the same fixture · WHEN `roadmap show --lens lanes`
  runs · THEN each lane's markers sit in the columns of their commits. Test:
  `conf meta/conformance/scenarios/tools/roadmap-history.toml`.
- **R9.3 — a branch no athlos claims is still drawn,** labelled with its branch name. Test:
  `unit meta/tests/test_roadmap_history.py::test_unclaimed_branch`.
- **R9.4 — a deleted branch keeps its lane.** GIVEN a carried job branch deleted after its ergon closed · WHEN the lanes
  run · THEN its lane has its carry commit, found by the athlos id in the commit subject, and an unknown fork point.
  Test: `unit meta/tests/test_roadmap_history.py::test_deleted_lane_by_subject`.

### R10-show-grammar — The `show` grammar and its fixed processing order · ADDED (D-A50-VERBS, D-A50-FIRST) · A50.2

`roadmap show` SHALL take one scope, one lens, one depth, the filters and a fold, and SHALL process them in the fixed order
roots, closure, session and harness filter, state filter, fold, depth cut, render.

- **R10.1 — the processing order.** GIVEN a backlog with a goal, its hard predecessors and a soft one · WHEN `roadmap show
  --goal <id> --depth athlos` runs · THEN the nodes are the goal's closure over hard edges, filtered, folded and cut in that
  order. Test: `unit meta/tests/test_roadmap_show.py::test_processing_order`.
- **R10.2 — the fold is `done` by default.** GIVEN a carried athlos · WHEN `roadmap show` runs with no `--fold` · THEN it is
  one line, `✓ <athlos> ◆<carry commit>`. Test: `unit meta/tests/test_roadmap_show.py::test_fold_default`.
- **R10.3 — a bad lens, flag or depth is refused in one line** that names the value and the accepted ones. Test:
  `unit meta/tests/test_roadmap_show.py::test_grammar_refusal`.
- **R10.4 — the first result.** GIVEN the backlog of this checkout · WHEN `roadmap show --goal A83 --depth athlos` runs ·
  THEN it prints the trunk of A83 to its athloses, its frontier and its critical chain. Test:
  `unit meta/tests/test_roadmap_show.py::test_first_result`.

### R11-renderers-and-html — The renderers, the HTML file and its display · ADDED (D-A50-TEXT-ALWAYS, D-A50-HTML, D-A50-DISPLAY) · A50.6

Every renderer SHALL be a pure function of the `--json` model; the text renderer SHALL print on every run except under
`--json` and `--digest`; the HTML file SHALL be one self-contained file that a display surface opens only when a probe has
verified it.

- **R11.1 — the renderers add no fact.** GIVEN one model document · WHEN the text, digest and HTML renderers run on it ·
  THEN each renderer reads no disk and no git, and every fact it prints is in the model. Test:
  `unit meta/tests/test_roadmap_html.py::test_renderers_pure`; `twin`.
- **R11.2 — the text is always printed.** GIVEN `--html` or `--open` · WHEN `roadmap show` runs · THEN the text is printed
  and the file is written; GIVEN `--json` or `--digest` · THEN no text is printed. Test:
  `unit meta/tests/test_roadmap_html.py::test_text_always`.
- **R11.3 — the HTML path.** GIVEN a project root named `P` and two of its worktrees · WHEN `roadmap show --html` runs in
  each · THEN both write `.tmp/roadmap/P/roadmap.html` under the main checkout, overwriting the earlier file; `--html PATH`
  writes to `PATH`. Test: `unit meta/tests/test_roadmap_html.py::test_html_path`.
- **R11.4 — self-contained.** GIVEN the written file · THEN it names no server, no external script or stylesheet URL, and
  carries the model as embedded JSON. Test: `unit meta/tests/test_roadmap_html.py::test_self_contained`.
- **R11.5 — the four views and the wave axis.** GIVEN the written file · THEN it holds a collapsible tree, the trunk with its
  critical chain marked, the branch lanes and the waves; its horizontal axis is labelled `wave` and carries no time label.
  Test: `unit meta/tests/test_roadmap_html.py::test_four_views_wave_axis`.
- **R11.6 — `--open` opens only through a verified surface.** GIVEN no verified surface, or none set in `[roadmap].display` ·
  WHEN `roadmap show --open` runs · THEN it prints the path and opens nothing. Test:
  `unit meta/tests/test_roadmap_html.py::test_open_only_probed`.
- **R11.7 — the path, never the content, reaches the model.** GIVEN `--open` under a model's invocation · THEN the stdout
  holds the path and none of the file's content. Test: `unit meta/tests/test_roadmap_html.py::test_stdout_path_only`.

The live run of the trunk — the stage on the other harness listed by `roadmap show --ergon` — is [trunk.spec](trunk.spec.md)
R4, athlos A83.2.

| Athlos | Requirements |
|---|---|
| A50.1 the roll-up and the sessions list | R1, R2, R3, R4, R5 |
| A50.2 the graph and the focus line | R7, R10 |
| A50.3 gather | R6 |
| A50.4 the skill that drives it (C154) | — (the skill's own trigger tests) |
| A50.5 the project status and the history (after A50.1, A50.2) | R8, R9 |
| A50.6 the interactive HTML view (after A50.2) | R11 |
