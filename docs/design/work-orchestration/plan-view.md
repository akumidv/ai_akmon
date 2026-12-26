# B3 — The plan view: the roadmap and the ergon roll-up

> Block of the [work-orchestration track](README.md) · ergon **A50** (the roadmap, widened) ·
> specification [plan-view.spec.md](../../specs/work-orchestration/plan-view.spec.md) · the roadmap's own design
> [roadmap-view](../roadmap-view.md) stays its owner for the graph and the focus line · decisions:
> [ADR 0034/D15](../../adr/0034-work-orchestration.md), §7.

## 1. The problem

Work now runs on several harnesses, in several sessions, across athloses and their worktrees. The
orchestrator must know **where and what** is happening — which session works where, on which
harness and model, what it changed — and everything a piece of work produced must be **gathered into
one working branch and never lost**. Asking a model to reconstruct that from transcripts is slow,
expensive and wrong in the details. It must be read by code from records that are already there.

The roadmap (A50) asked the same of the backlog: a deterministic view of the plan graph, its trunk
and its frontier, with a short digest for the model's context and a fuller view for the owner. It
was designed and parked, and nothing of it is built. The two views are one tool.

## 2. Current truth — what can already be read without a model

| Fact | Reader | Where |
|---|---|---|
| ergons, their state, athlos count, branch | `park list` | `tools/park/park.py` — `list_ergons` |
| worktrees and backup branches (`_aitna/` or harness-named), with ergon, athlos, clean, ahead, state (ready · carried · backup · working), the squash and the removal commands | `park worktrees` | `list_worktrees`, `format_worktrees` |
| the holder of a unit: harness, session, machine, worktree | `read_lease` | the `HOLDER` file |
| the plan's athlos lines: tasks, after, paths, harness, result | `parse_plan`, `parse_athlos_line` | `PLAN.md` |
| the backlog rows, their edges (`after`, `blocked (after X)`, `relates`) | the row parser | `tools/tasks/` |
| sessions, their harness and model, where they work, what they decided | — | **B2's checkpoint** (new) |
| what a routed call cost and who labelled it | — | **B1's evaluation rows** (new) |

## 3. The design

### 3.1 One tool, two verbs, no model

`akmon tool roadmap` (C152's planned home, `tools/roadmap/`, with its JavaScript twin) reads files and
git, and **calls no model**. It has two verbs:

| Verb | Shows |
|---|---|
| `roadmap show` | one view of one scope, cut by a lens and by filters (below) |
| `roadmap gather <id>` | the carry plan into its working branch, §3.4 |

`roadmap show` takes a scope, a lens, a depth, filters and a fold:

- **scope**: `--goal`, `--task`, `--ergon` or `--athlos` names the root; with none, the whole checkout;
- **lens**: `--lens tree|trunk|sessions|lanes|blockers` — `tree` is the roll-up of §3.2 and the project
  status of §3.6, `trunk` the graph of §3.7, `lanes` the branch history of §3.6, `sessions` the live
  checkpoints, `blockers` what holds a unit back;
- **depth**: `--depth` cuts the tree at a level, e.g. `--depth athlos` or `--depth scenario`;
- **filters**: `--harness`, `--state`, `--session`; the default fold is `--fold done`.

The processing order is fixed:
1. roots: the scope's nodes;
2. closure: for a goal, upward through its hard predecessors; for a task, an ergon or an athlos, downward;
3. session and harness filter;
4. state filter;
5. fold (`--fold done` by default: a carried athlos is one line, `✓ A85.1 ◆4f677c4`);
6. depth cut;
7. render.

The **focus line** (*goal › now › next*) is the first line of `show`'s text output whenever the scope has
a goal (`--goal`, or the whole checkout). It is not a lens, and there is no `roadmap focus` verb
(D-A50-FOCUS-HOME, §7).

**The state is read once, by park.** `park state` is the whole-checkout collector: athloses, their links,
leases, checkpoints, branches, fork points and carry commits. It lives in a module of its own,
`tools/park/state.py`, with its JavaScript twin `js/tools/park/state.mjs`, not inside `park.py`. A50.1 builds
the collector; the roll-up of §3.2 is its first reader (D-A50-STATE-ATHLOS). `park worktrees` renders from the same
collector, so no two commands can disagree about one fact. Roadmap adds the backlog, the specifications, the
graph, the filters and the rendering on top of it.

**One model, several renderers.** The model is the `--json` document: nodes, edges, lanes and sessions.
Each renderer is a pure function of it and adds no fact:
- **text** — the default, printed on every run except under `--json` and `--digest`; with `--html` or
  `--open` the text is printed and the file is written as well;
- `--digest` — a fixed-size summary meant for a model's context;
- `--json` — for the orchestrator;
- `--html [PATH]` — the interactive file, §3.7.

The owner's view is never injected into a context; the digest is.

### 3.2 The roll-up of one ergon

One row per athlos, joined from the records of §2 — all by code:

```
A85 launch-and-routing · working branch _aitna/A85-launch · 4 athloses

athlos  state    branch / worktree             session (harness model)        changed      carried  overlap
A85.1   done     _aitna/A85-launch.1  clean    claude-4f2a (claude opus)      7 paths      yes      —
A85.2   working  _aitna/A85-launch.2  2 dirty  pi-91be (pi qwen…-max@high)    3 paths +2   no       —
A85.3   working  _aitna/A85-launch.3  clean    codex-7c10 (codex sol)         5 paths      no       tools/model_routing/routing.py ↔ A85.2
A85.4   open     —                    —        —                              —            —        —

sessions without a unit: claude-0a11 (claude sonnet) on main, state waiting-owner
stale: A85.3 lease older than its checkpoint by 3 sessions
```

- **changed** is `git diff --name-only <base>..<branch>` plus the worktree's uncommitted paths — read,
  never stored (B2 §3.2).
- **carried** is decided by content, at the carry: some commit of the working branch after the fork
  point holds every path the branch changed with the branch tip's content — that commit is the **carry
  commit**. Comparing with the working branch's *current* tip is wrong: once a later commit edits one of
  those paths, a carried branch reads as not carried (found when A86.1 and A89.1, both carried, showed as
  `not-carried backup` after A85.1 landed). `park worktrees` takes the same rule; the roll-up and the
  history read the carry commit from it.
- **overlap** names the paths two live athloses both change — the parallel rule of the track README
  made visible before it becomes a merge conflict.
- **binding** — the branch and worktree of an athlos are decided in this order: a live lease, then the branch
  name (`_aitna/<id>-<name>.<n>`), then the athlos record. A disagreement between them is shown as `stale`.
  `athlos_doc_for` stops recording the caller's current branch (D-A50-BINDING); the fix belongs to A50.1.
- **stale** names a lease without a recent checkpoint, a checkpoint without a lease, a worktree no
  athlos claims, a branch no worktree holds, and a binding that disagrees (above).

### 3.3 What the records must carry — the storage requirements

So that the tool reads everything quickly, by code, and never needs a model:

1. **A machine header in one format.** Every record the tool reads — the park note, the athlos file,
   the plan's lines, the checkpoint, the brief, the report — carries its facts in the park note's
   fenced `key: value` header, flat, one field per line, lists comma-separated. A field the format
   does not know is refused by its writer, so a reader never guesses.
2. **Rows in JSON lines.** Evaluation rows, outcome rows and the decision journal are JSONL, one
   object per line, appended; a torn last line is ignored.
3. **Stable keys, no dates.** A session by its harness and id, a unit by its id, a call by its
   `call_id`; order is the file's order.
4. **Git facts are read, not written.** Changed paths, commits, ahead and behind, carried or not.
5. **One writer per file**, so no reader ever sees two versions of one fact.
6. **One place per kind**, resolved through the main checkout: `.ergon/` for units,
   `.ergon/*/sessions/` and `.ergon/sessions/` for checkpoints (B2 §3.3), `.local/*.jsonl` for rows. The tool reads a handful of
   directories and a few git commands (`worktree list --porcelain`, `for-each-ref`, `diff --name-only`
   per branch) — no transcript is opened.

### 3.4 Gathering into one working branch

Each ergon names its **working branch** — the branch its athloses are carried into: the `branch` field of the
plan's header (beside `id`, `name`, `title`, `tasks`), by default the branch the owner's main checkout is on.
`park` reads the header field by field and ignores none it knows; A50.1 adds `branch` to its header type. `roadmap gather <id>`:

- lists the finished athloses whose branches are not carried, in the plan's `after` order;
- refuses to order two whose changed paths overlap until the plan says which goes first;
- prints, for each, the squash the guardrail already prescribes (`git merge --squash <branch>` and
  its commit message) — the owner runs it or asks the agent to;
- after the owner says it is done, confirms each carry by content, and only then prints the
  worktree's removal; the branch is deleted only when the content check passes and no lease is live.

Nothing is gathered by the tool on its own, and nothing is lost: a branch without a confirmed carry
stays, and the roll-up keeps showing it.

### 3.6 The project status and the history (D-A50-PROJECT-STATUS)

The owner asks for the state of the project, not of one ergon: what was built, what is in flight, which
specification each piece serves, and how the branches ran. Two lenses of `show` answer it, both read by code:

- **status** — `roadmap show --lens tree` over the active ergons: the focus line, then each active ergon's
  roll-up rows with one more column,
  **spec**: the athlos's scenarios counted from its steps and the specification that tags it — `done`
  (step checked, test exists), `failing` (step checked, test missing), `open` — as `9/9` or `3/7 (1
  failing)`, read through the specification check's own readers (`tools/spec.py`), never re-parsed.
- **history** — `roadmap show --lens lanes`: the working branch as a line of commits, each job branch a
  lane under it:

  ```
               cf6bd16  f3934cd  76fefa8  fb0a6ea  e3d083e  a3774fb  4f677c4
  main         ───●────────●────────●────────●────────●────────●────────●──────────▶
  A83.1           ○═════════════════◆
  A89.1                             ○════════◆
  A86.1                                      ○════════◆
  A85.1                                      ○════════╪═════════════════◆
  A85.2                                                                 ○═════════⏳
  ```

  `○` the fork point (`git merge-base`), `╪` the working branch merged into the job branch, `◆` the carry
  commit (§3.2), `⏳` open; a squash carry leaves no merge in git's own graph, so the lanes are
  computed, never read from `git log --graph`. A lane is labelled with its athlos, and its row in
  `--json` carries the branch, the commits and the specification state. A branch no athlos claims is a
  lane labelled with its branch name.

**A deleted branch keeps its lane (D-A50-DELETED-LANE (b)).** A job branch is deleted only when its ergon
closes. Its lane stays in the history with its carry commit, found by the athlos id in the commit subject
(`A85.1: …`, the form the carries already use); its fork point is unknown and is shown as such. Nothing is
recorded for it: the park records are not in git, so the history is read from git alone.

Both are views for the owner and digests for the orchestrator (§3.1). The entry for a person is the
skill of A50.4 — *project status*, *what is where*, *show the branches* — which routes to `roadmap show`
and owns no rule; the work is the tool's.

### 3.5 How the head session uses it

The orchestrator reads `roadmap show --ergon <id> --digest` at the start of a turn instead of recalling what
its stages did; a stage's report and checkpoint are what feed it. The whole track is debugged this
way: the head session of A83 orchestrates the blocks B1–B7 as ergons, and every component is tried on
the track itself first.

### 3.7 Graph operations

**Trunk.** The trunk of a goal is its closure over hard edges (`after`) only. Refinements are folded into
their parent and are not drawn as a path of their own (`relates` and soft edges do not count).

**Critical chain (D-A50-LENGTH (a)).** The critical chain is the longest sequential chain inside the trunk.
Its length is the number of unfinished athloses on it; on a tie, the chain with more open scenarios wins.
A task without an ergon weighs 1 and is marked `unplanned`. The length is a lower bound on the work left,
not an estimate: there are no dates and no durations, and weighting by effort stays a later layer.

**Practices.** The view borrows these, in short form:

| Practice | What the view takes |
|---|---|
| WBS (work breakdown structure) | the tree goal → task → ergon → athlos → step → scenario → test; work with no plan is `unplanned` |
| Critical path method | the longest chain, flagged `critical`, with unit weights only |
| Rolling wave | planning depth may differ from branch to branch of the tree, and the difference is shown |
| Kanban | unfinished work is the live leases; flow stages open → ready → working → ready-to-carry → carried |
| Burn-up | the share of scenarios with a test, counted from tracked files (specifications and tests) over the carry commits, since the ergon records are not in git |
| Stacked branches (Graphite, Sapling) | a branch grown from another job branch is shown; `gather` carries bottom-up |

**The HTML view (D-A50-HTML (a)).** One self-contained file: no server, no CDN, the JSON model embedded.
It is written to `.tmp/roadmap/<project>/roadmap.html` under the main checkout, where `<project>` is the name
of the project's root directory, so every worktree of one project writes the same file and different projects
never overwrite each other. Each run overwrites it, so a reload shows the new state. `--html PATH` overrides
the path. It has four views:
- a collapsible tree;
- the trunk, with the critical chain highlighted;
- the branch lanes of §3.6;
- waves in place of a Gantt chart.

**Why waves, not a Gantt chart.** A Gantt chart needs a time axis, and there is none: commit times mark
moments, not durations, and say nothing about the future. The wave axis is ordinal. The past is ordered by
the carry commits, then a line marks *now*, and the future is ordered by dependency waves. The axis is labelled
"wave", never "time".

**Display (D-A50-DISPLAY (a)).** `roadmap show --open` opens the file only through a display surface that a
probe has verified; otherwise it prints the path and opens nothing. The default surface is set by
`[roadmap].display` in `.akmon.toml`. The first surface to probe is VS Code, then `file://` through the browser
tool of A82, partly measured (M240, M243). The model passes only the path, never the file's content, so the
view stays out of its context. Until a surface is probed, `--open` prints the path.

## 4. Grounds

**Read by code.** The facts exist in files and git; a model reading transcripts is slower, costlier
and wrong in exactly the details the roll-up exists for. *Rejected:* a model-written status.

**One tool for the roadmap and the roll-up.** Both join the same records; two tools would be two
parsers of one format. *Rejected:* extending `park` with a view — `park` changes state, the view only
reads, and the roadmap's graph is not a park concern.

**Gather prints, the owner carries.** Carrying into the owner's branch is the owner's (the commits
guardrail). The tool makes the carry cheap and checkable, never automatic.

## 5. What it takes from A50

The graph, the focus line and the frontier digest are A50's design, unchanged; C152 (the tool) and
C154 (the skill) are this block's athloses. A50's codes are answered: **D-A50-STATUS-SET** (b) — the status table covers the athloses of the active ergon by
default; **D-A50-ERGON** (a) — the A50 ergon is the roadmap's one folder, the three old roadmap kits move into its
`materials/`, and its athloses are this block's A50.1–A50.4. D-FOCUS-LABEL stays as roadmap-view decides it.

## 6. The trunk

The track's trunk ends in this block: the roll-up lists the stage that ran on another harness — its
harness, model, worktree and changed paths. The roll-up (`roadmap show --ergon <id>`) and the sessions lens come
first as trunk inputs (A50.1). The first result is `roadmap show --goal A83 --depth athlos`, the first step of
A50.2 (D-A50-FIRST (a)): the trunk, the frontier and the critical chain of A83. The focus line and `gather` follow.

## 7. Decisions taken

| Code | The owner's answer | Where |
|---|---|---|
| **D-B3-TOOL** | (a) one read-only tool `tools/roadmap/` for the graph and the roll-up, on park's readers | ADR 0034/D15 |
| **D-B3-WORKING-BRANCH** | (a) the plan header's `branch` field, by default the owner's current branch | ADR 0034/D15 |
| **D-A50-STATUS-SET** | (b) the athloses of the active ergon | [roadmap-view](../roadmap-view.md) |
| **D-A50-PROJECT-STATUS** | the project view joins the roadmap, the roll-up, the specification state and the branch history: status and history are lenses of `roadmap show`, the A50.4 skill as the entry; carried is decided at the carry commit | §3.1, §3.2, §3.6 |
| **D-HISTORY-WHERE** | (b) the branch history is a command, not a picture redrawn in chat: `roadmap show --lens lanes`, in the read-only tool by D-B3-TOOL | §3.6 |
| **D-A50-ERGON** | (a) the A50 ergon is the roadmap's one folder | `meta/TASKS.md` A50 |
| **D-A50-HISTORY-HOME** | (b) park owns the whole-checkout collector `park state` in its own module; `park worktrees` renders from it; roadmap adds the backlog, specifications, graph, filters and rendering | §3.1 |
| **D-A50-VERBS** | (a) `roadmap show` with lenses, and `roadmap gather`; the former verbs are lenses of `show` or dropped | §3.1, §3.6 |
| **D-A50-LENGTH** | (a) the critical chain is measured in unfinished athloses, ties by open scenarios; a task without an ergon weighs 1 and is `unplanned` | §3.7 |
| **D-A50-BINDING** | (a) an athlos's branch: live lease, then branch name, then record; a disagreement shows `stale`; `athlos_doc_for` stops recording the caller's branch | §3.2 |
| **D-A50-DELETED-LANE** | (b) a deleted branch's lane keeps its carry commit, found by the athlos id in the commit subject; fork point unknown; job branches deleted only when the ergon closes | §3.6 |
| **D-A50-DIGEST-BOUND** | (a) `--digest` prints at most 20 lines, the open athloses first | §3.1, spec R4 |
| **D-A50-TEXT-ALWAYS** | (a) text is printed on every run except `--json` and `--digest`; with `--html` or `--open`, text and file both | §3.1 |
| **D-A50-HTML** | (a) one self-contained HTML file with four views, written to `.tmp/roadmap/<project>/roadmap.html` and overwritten each run | §3.7 |
| **D-A50-DISPLAY** | (a) `--open` only through a probed surface, else the path; `[roadmap].display` in `.akmon.toml`; VS Code first, then `file://` through A82's browser | §3.7 |
| **D-A50-FIRST** | (a) the first result is `roadmap show --goal A83 --depth athlos`, the first step of A50.2 | §6 |
| **D-A50-FOCUS-HOME** | (a) the focus line is the first line of `show`'s text output whenever the scope has a goal (`--goal`, or the whole checkout); no `roadmap focus` verb and no focus lens | §3.1, spec R7.2 |
| **D-A50-STATE-ATHLOS** | (a) the `park state` collector (`tools/park/state.py` with its JavaScript twin `js/tools/park/state.mjs`) is built in A50.1; the roll-up is its first reader | §3.1, PLAN A50.1 |
| **D-A50-TEST-NAMES** | (a) test file names stay as they are: they name the subject tested, not the command; no rename | spec test references |
| **D-A50-STATUS-LENS** | (a) status is the `tree` lens over the active ergons; the A50.6 paths `tools/roadmap/`, `js/tools/roadmap/`, `meta/tests/test_roadmap_html.py` are confirmed | §3.6, PLAN A50.5, A50.6 |
