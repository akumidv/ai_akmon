# B3 — The plan view: the roadmap and the ergon roll-up

> Block of the [work-orchestration track](README.md) · ergon **A50** (the roadmap, widened) ·
> specification [plan-view.spec.md](plan-view.spec.md) · the roadmap's own design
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
| worktrees and `_aitna/` branches, with ergon, athlos, clean, ahead, state (ready · carried · backup · working), the squash and the removal commands | `park worktrees` | `list_worktrees`, `format_worktrees` |
| the holder of a unit: harness, session, machine, worktree | `read_lease` | the `HOLDER` file |
| the plan's athlos lines: tasks, after, paths, harness, result | `parse_plan`, `parse_athlos_line` | `PLAN.md` |
| the backlog rows, their edges (`after`, `blocked (after X)`, `relates`) | the row parser | `tools/tasks/` |
| sessions, their harness and model, where they work, what they decided | — | **B2's checkpoint** (new) |
| what a routed call cost and who labelled it | — | **B1's evaluation rows** (new) |

## 3. The design

### 3.1 One tool, two scopes, no model

`akmon tool roadmap` (C152's planned home, `tools/roadmap/`, with its JavaScript twin) reads files and
git, and **calls no model**:

| Verb | Scope | Shows |
|---|---|---|
| `roadmap graph` | the backlog | the plan graph: hard and soft edges, the trunk to a goal, the frontier, unparsed rows ([roadmap-view](../roadmap-view.md)) |
| `roadmap focus` | the backlog | the focus line *goal › now › next* |
| `roadmap ergon <id>` | one ergon | the **roll-up**, §3.2 |
| `roadmap sessions` | the checkout | every live checkpoint: session, harness, model, unit, worktree, state, next |
| `roadmap gather <id>` | one ergon | the carry plan into its working branch, §3.4 |
| `roadmap status` | the project | every active ergon's roll-up in one view, its athloses with their specification state, under the focus line (§3.6) |
| `roadmap history [<id>]` | the project or one ergon | the working branch with a lane per job branch: where it forked, where main was merged into it, which commit carried it, what is still open (§3.6) |

Every verb prints a view for the owner and takes `--json` for the orchestrator, and `--digest` for a
fixed-size summary meant for a model's context. The owner's view is never injected into a context.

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
- **stale** names a lease without a recent checkpoint, a checkpoint without a lease, a worktree no
  athlos claims, a branch no worktree holds.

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
specification each piece serves, and how the branches ran. Two verbs answer it, both read by code:

- **`roadmap status`** — the focus line, then each active ergon's roll-up rows with one more column,
  **spec**: the athlos's scenarios counted from its steps and the specification that tags it — `done`
  (step checked, test exists), `failing` (step checked, test missing), `open` — as `9/9` or `3/7 (1
  failing)`, read through the specification check's own readers (`tools/spec.py`), never re-parsed.
- **`roadmap history`** — the working branch as a line of commits, each job branch a lane under it:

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

Both are views for the owner and digests for the orchestrator (§3.1). The entry for a person is the
skill of A50.4 — *project status*, *what is where*, *show the branches* — which routes to these verbs and
owns no rule; the work is the tool's.

### 3.5 How the head session uses it

The orchestrator reads `roadmap ergon <id> --digest` at the start of a turn instead of recalling what
its stages did; a stage's report and checkpoint are what feed it. The whole track is debugged this
way: the head session of A83 orchestrates the blocks B1–B7 as ergons, and every component is tried on
the track itself first.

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
harness, model, worktree and changed paths. So the first athlos here is `roadmap ergon` and
`roadmap sessions`; the graph, the focus line and `gather` follow.

## 7. Decisions taken

| Code | The owner's answer | Where |
|---|---|---|
| **D-B3-TOOL** | (a) one read-only tool `tools/roadmap/` for the graph and the roll-up, on park's readers | ADR 0034/D15 |
| **D-B3-WORKING-BRANCH** | (a) the plan header's `branch` field, by default the owner's current branch | ADR 0034/D15 |
| **D-A50-STATUS-SET** | (b) the athloses of the active ergon | [roadmap-view](../roadmap-view.md) |
| **D-A50-PROJECT-STATUS** | the project view joins the roadmap, the roll-up, the specification state and the branch history: `roadmap status` and `roadmap history` in the tool, the A50.4 skill as the entry; carried is decided at the carry commit | §3.1, §3.2, §3.6 |
| **D-HISTORY-WHERE** | (b) the branch history is a command, not a picture redrawn in chat: `roadmap history`, in the read-only tool by D-B3-TOOL | §3.6 |
| **D-A50-ERGON** | (a) the A50 ergon is the roadmap's one folder | `meta/TASKS.md` A50 |
