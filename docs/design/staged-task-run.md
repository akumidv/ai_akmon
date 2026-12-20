# The staged task run: one stage per launch, derived from the task's state

> **Stage: sketch.** Task: A96. Decisions: its own ADR, not yet written (D-A96-ADR (b)); the open choices are §10.
> Specification: its own file, not yet written; it is the next step after the choices (§11). It builds on the
> work-orchestration track — the specification lifecycle ([spec-notation](work-orchestration/spec-notation.md)) and the
> task model ([task-model](work-orchestration/task-model.md)) — without being one of its blocks.

## 0. The wider question this is a first cut of

> **Status: a sketch.** The owner's framing: stages, review, sessions and a stage's end are all one question —
> how the solving of a task is split into roles or stages, where one autonomous agent's own judgement ends, and where
> instead several autonomous agents each work their own narrow part of the pipeline, compete, and judge each other's
> results independently. That question needs its own design work; this file is a first cut from one angle (the
> stage read from the task) and is not ready for decisions until the wider split is drafted. It is separate from how
> an agent asks the owner (A97).

Questions the wider design must answer before §10 is decided:

- **The unit of autonomy.** One agent carrying a task through every stage under confinement, or one agent per stage
  whose output the next agent takes as input and may reject.
- **Independent judgement.** A check stage done by an agent that never saw the producing session, of another model
  family where one exists (ADR 0024's second opinion, made a stage), and several producers competing on one task with a
  judge choosing — when each is worth its cost.
- **Who closes a stage.** The producer's own exit move (§6), the judge's verdict, or the owner's — by risk.
- **Hand-offs.** What passes between stages (the specification, the brief, the report) so that a fresh agent needs no
  conversation (spec-notation §6.4, the brief of sessions-and-checkpoints §3.7) — a concrete shape: the base commit,
  the contract section it builds against, what is out of its zone, where its report goes, and the line that marks the
  report complete.
- **Reconciling competitors.** When several producers or several checkers work one task, one judge with a clean
  context reconciles them into one verdict.

### 0.1 What the practice shows

[a96-stage-practice](../../meta/experiments/a96-stage-practice.md) measures how eleven projects of one owner split their
work (1001 delegations, the owner's turns about roles and stages, the review passes, the hand-offs); two readers drew
conclusions from it independently and Codex reviewed the synthesis. What holds, with its limits — one owner, one
workflow standard, most delegations in three projects, no measure of output quality:

- **A stage breaks where a decision arrives inside it.** Implement went wrong when a design question came up during
  the build or a contract, name or math choice was made in it. The fence that worked: the implementer decides no
  contract, name or math; its questions go into its report.
- **A producer's "done" does not close a stage.** 9 of 16 zones reported done with green gates and still needed rework.
  A non-producer checking the tree and the gates caught it.
- **The owner pays for every stage launch and relay.** Heads lived long (up to 29 compactions); the owner refused
  fresh sessions when they meant relaunching and relaying by hand (≈200 turns of prompts for other sessions, pasted
  outputs and checkpoints, overlapping), and ran 134 of 140 compactions himself.
- **Review is already a structured stage:** per-axis passes, a findings ledger, a clean-context auditor, the head
  reconciling, a cross-family pass at some gates. The one process error caught (a ledger seeded from the wrong review)
  was caught by the same-family clean-context auditor.
- **Where the work happens broke often:** shared-tree collisions, a wrong base, permission prompts outside the
  project, a lost hand-back.
- **Competition** — several producers, one judge — was never tried.

## 1. The problem

An autonomous run — `AKMON_ACTOR=autonomous`, nobody attending, every ask a deny (ADR 0025/D01, D06) — may build
only what an owner already checked: a consequential choice is the owner's before it is built (the common
guardrail), and the specification lifecycle puts the owner's acceptance at stage 2, before the code
([spec-notation](work-orchestration/spec-notation.md) §3). But nobody writes a specification when a task is created. A task reaches a
run from a selection — a person, or a classifier that marks a task fit for an agent — with a title, a description
and an accept-when, and no specification. So today an autonomous run either takes no task beyond the small ones, or
specifies and builds in one breath, and the owner's decision comes after the code it governs.

The fix is to cut the run at the lifecycle's own seams: one launch does one stage — **specify**, **spec review** or
**implement** — and stops; the next stage is a new launch. Which stage a launch does is read from the task, never
passed in, so whoever launches runs (an orchestrator, a scheduler, the owner by hand) needs no notion of stages: it
launches on a task's change of state, and the task says what comes next.

## 2. Current truth — the delta base

| What exists | Where | What this block adds |
|---|---|---|
| The actor per run, from the launcher's environment: `AKMON_ACTOR` (default `developer`), `AKMON_RUN_BRANCH` for an autonomous run's own branch | `common/access_matrix.py`, ADR 0025/D01 | the task the run is pinned to, and its stage |
| The actor × action × place matrix | `common/access_matrix.json`, ADR 0031/D07 | rows keyed by stage: which paths a stage may write |
| The lifecycle and its stages 0–6; the spec's `Stage:` line `proposed` → `accepted` → `landed` | [spec-notation](work-orchestration/spec-notation.md) §3, `tools/spec.json` | the stage of a *run*, read from that line |
| Scale: uncertain, large, medium, small; small takes no specification | [spec-notation](work-orchestration/spec-notation.md) §3.1 | scale as an input to the stage |
| A large change merges its accepted specification first; the implement stage starts in a fresh session | [spec-notation](work-orchestration/spec-notation.md) §6.3, §6.4 | reused as is: §6.4 is the one-stage rule for implement, made general |
| The task record, readiness before a task is taken, adapters with `set_status` and `comment`, statuses `active` · `blocked` · `deferred` · `done` | [task-model](work-orchestration/task-model.md) §3.1, §3.3, §4 | the states a staged run reads and the transitions it may make |
| The lease: `park unpark` / `hold` write a holder file, the only session-keyed record | `tools/park/park.py`, [sessions-and-checkpoints](work-orchestration/sessions-and-checkpoints.md) | the place a run's pinned stage is kept (D-A96-PIN) |
| `[git] default_branch` read from the record | `hooks/hook_core.py` (C241), `tools/spec.py --target` (A89.4) | the branch a merge must reach before a task leaves review |
| `tools/task.py` with `check` and `ready` | `tools/task.py` | a `take` verb that derives and pins the stage |

No design or ADR defines the stage of a run, and none rejects one.

## 3. The stage is derived, never passed

When a run takes its task, `akmon tool task take <id>` reads four things and derives the stage:

1. the task's status and labels, through its tracker's adapter (task-model §4);
2. the task's scale — a `Scale:` field when the selection wrote one, else classified by spec-notation §3.1;
3. the specification's `Stage:` line, on the task's branch or on the default branch;
4. nothing from the environment: no launch variable names a stage, and one that does is ignored.

It pins the stage in the run's record beside the task id and the actor (§6), and the session's hooks read it from
there. An orchestrator still decides only when and whom to launch.

## 4. The stages

The first row that holds decides, read from the top.

| Task state | Stage | Role | Exit |
|---|---|---|---|
| open, marked for an agent, scale small | **implement** | engineer | code-flow on the task's branch, a pull request; the task to *in review* |
| open, marked for an agent, an `accepted` specification on the task's branch or the default branch | **implement** | engineer | as above, on the same branch and pull request as the specification |
| open, marked for an agent, scale medium, large, uncertain or unknown, no specification or a `proposed` one | **specify** | architect | a `proposed` specification (and ADR text when the change needs a decision) on the task's branch, a draft pull request; the task to *in review* with *supervision* |
| in review, a pull request of the task with no verdict on its current revision | **review** | review | the tree and the gates checked at that revision; findings returned (§7), or the verdict recorded for the person who merges |
| in review, *supervision*, a `proposed` specification on the task's branch | **spec review** | review | approved: the line set to `accepted` and committed, *supervision* removed, the task back to *open*; rejected: a comment saying why, the task back to *open* |

- **Unsure means specify.** When the scale cannot be read and the run cannot tell small from medium, it takes
  specify: that costs one review round, while the other error costs code built on an undecided choice. A change
  that outgrows its scale while built stops and is re-scaled (spec-notation §3.1).
- **Uncertain** takes specify too; the specify stage may open a hypothesis in peira ([peira](work-orchestration/peira.md)) as its output instead of a
  specification, and the task waits for its verdict.
- **Where the specification lives** follows spec-notation §6.3: a medium change keeps its specification and its code
  on one branch and one pull request, a draft until implement publishes it; a large change's specification is merged
  into the default branch first, and each implementation task names it and is one implement run.
- *open*, *in review*, *supervision* and *marked for an agent* are the model's words; how each maps to akmon's
  statuses and a tracker's labels is D-A96-STATUS.

### 4.1 Exits other than a stage

A run that takes a task may find it cannot do any stage; each case is its own outcome, so a run never stalls or loops:

- **a question mid-stage** — a choice outside what the stage may decide (a contract, a name, math, anything the
  specification leaves open): the question goes into the stage's report, the affected work stops, the task waits
  with *supervision*; when the question is answered the answer is recorded as an addendum to the specification or
  the brief, and the stage resumes on the same branch. Whether the resumption reuses the session or starts a fresh one
  is open (§10);

- **cannot take** — the task cannot be read or is outside what an agent may do: one batch, previewed — a comment
  saying why, *supervision* set, the agent mark removed, the task to *needs description*;
- **already solved** — the change is already on the default branch: a comment naming where, the task to review;
- **blocked** — another task must land first: *blocked*, with the link to the blocking task.

A launcher relaunches a task only on a change of its state, so none of these is retried by itself.

## 5. Who approves a specification

At the spec review stage an agent may set `Stage: accepted` only on a specification that **cites no ADR block not
yet accepted and carries no `[OPEN D-…]` marker** — one that needs no owner decision. A specification with either is
approved by a person: the owner accepts the ADR block first ([design-flow](../../pipelines/design-flow.md) 8), and only then may the line move. An
agent that may not approve leaves the task in review with *supervision* and a comment naming the block or the marker.

The check is mechanical — `tools/spec.py` already resolves markers and block links — so the hook enforces it
(§7), not the model's discipline.

## 6. One stage per session

Every session pinned to a task, attended or autonomous, works only its pinned stage's repertoire:

| Stage | May write | May not |
|---|---|---|
| specify | the specification, design and ADR folders; the task's description and comments | code, tests, any other path |
| spec review | the `Stage:` line of the task's specification (under §5), comments | anything else |
| implement | everything code-flow writes | a specification's `Stage:` line; a move of its own task past *in review* |

**The exit transition ends the stage.** Once the run makes its stage's exit move on the tracker, every later tool
call of that session is denied with one line naming the stage that ended and saying that the next stage is a new
launch. The next stage is always a new session — an orchestrator's or the owner's — which is spec-notation §6.4 made
general: rejected options of one stage do not leak into the next.

A session pinned to no task is not confined: an attended session that never ran `take` works as today. An
**autonomous** session that never ran `take` is the opposite case: it fails closed — the hook stops it at its first
call — since an autonomous run has nothing to work but a pinned task.

The run's record is written only by `take`: the hook denies the session's own writes to it, so a session cannot
re-pin itself to another stage.

Every outward write a stage makes — a tracker comment, a label, a status, a pull request — is previewed and then
confirmed as one batch, under the same outward-write guard as any session.

**The carrier is per harness** (the agent-harness profile): the stage table is stated once, as data beside
`take`; each harness's adapter enforces it through the tool guard it has, and a harness that cannot deny every later
call states the gap. Whether a harness can end a session from a hook, rather than deny each call, is a probe, not
an assumption (D-A96-STOP).

### 6.1 Raw material for D-A96-STOP

Mechanisms seen in practice, recorded as input only:

- **Deny with a stop reason on the tool guard.** A pre-tool hook answers the first call after the exit move with a
  deny carrying a stop reason; Claude Code ends the turn on it, while Codex, Qwen Code and Gemini only deny that call,
  so the session keeps calling and keeps being denied.
- **A Stop hook that blocks once.** Claude Code's `Stop` with `decision: block` buys one more turn, and the next `Stop`
  carries `stop_hook_active` (M150); Codex has no main-agent stop event (M88, M151). A Stop hook therefore cannot end a
  session early; it can only refuse to let a turn end silently.
- **The launcher's budget.** A wall-time or turn budget at launch (`--max-wall-time` for headless Qwen, exit code 55)
  ends the process from outside, regardless of what the model does.
- **A level-triggered launcher.** The launcher compares each task's (id, state) with a ledger on a schedule and
  launches only on a new pair; a run that ended without a transition is listed for the owner instead of relaunched.

So a stage's end is reliable only from outside the session — a launcher budget, or a launcher that reads the
tracker — while the in-session guard is a best effort whose strength differs per harness and must be measured on
each (the agent-harness profile).

### 6.2 What closes a stage, and where it works

- **A stage is closed by a check, not by its producer.** The producer's report ends with a ready line naming the revision
  it covers; a non-producer — the head or a check stage — verifies the tree and the gates at that revision, and only
  then is the exit move made. An outward move (publish, merge) stays a person's.
- **Two roles for judgement:** the head reconciles the passes of a check; a clean-context auditor judges the assembled
  verdict. A cross-family pass is used at high-stakes gates, and its claims are verified before they count.
- **A side observer's flag** — a delegate that sees a contract or math choice made where it should not be — reaches the
  head as a finding, not through the owner.
- **Each producing stage works in an isolated workspace inside the project, on the right base;** the owner's checkout
  is never shared. The mechanism (a worktree per stage, or another) is left to the specification.

## 7. Leaving review

| Move | Whose | When |
|---|---|---|
| in review → merged (the tracker's "test" or "done" state) | the reviewer | after the decision to merge and the merge itself, into the repository's `[git] default_branch` as the forge reports it, no pull request of the task open, every blocking task closed |
| in review → returned (the tracker's "fix" state, or *open* where there is none) | an agent at a check stage only — spec review, or the review of an implementation | findings on an implementation; the output says when it fell back to *open* |
| in review → *open* | an agent at the spec review stage | a rejected specification |
| in review → needs description | an agent at a check stage | a task that cannot be read (task-model §3.3 says *not ready*) |
| merged → verified, and every other move from review on | a person | — |

- **Review rounds are bounded:** two return-and-fix rounds, then an escalation to a person; what is left goes to the
  pull request's description for the person who merges. Practice needed up to three rounds; the bound is revisited
  from measured counts.
- **Supervision on a pull request** is set and cleared by the reviewer; the implementing stage never touches it.
- **Follow-up tasks** a run files are capped (three per task), so a run cannot turn one task into a backlog.

The implement stage never moves its own task past *in review*: the move to merged is the reviewer's. Merge itself
stays the owner's (ADR 0029/D09; an autonomous run opens a pull request, never merges).

The moves are written against the model's names; each adapter maps them to its tracker's workflow, the way
`set_status` maps statuses today (task-model §4), and a tracker without a state gets the fallback the table names.

## 8. Carriers

| Zone | Carrier | Change |
|---|---|---|
| Z0 launch and hand-back | the launch layer ([launch-and-routing](work-orchestration/launch-and-routing.md)), the brief and the report ([sessions-and-checkpoints](work-orchestration/sessions-and-checkpoints.md) §3.7) | a head or a scheduler starts the next stage and takes its report back without the owner relaying (§0.1) |
| Z1 take | `tools/task.py` (`take`), the stage table as data beside it, the run record (D-A96-PIN) | derive and pin the stage (§3, §4); refuse a task no row matches, naming why |
| Z2 confinement | `hooks/hook_core.py`, `common/access_matrix.json`, `hooks/README.md` | per-stage write rows (§6); the deny after the exit move; the approval check (§5) |
| Z3 review exits | the task model's transition verb over the adapters (`local`, `github`), `pipelines/tasks.md` | the moves of §7, the merged move gated on the default branch |
| Z4 the pipeline | a staged-run section in `pipelines/spec-flow.md` or a new `pipelines/task-run.md`, rendered from the table; `rules/unattended.md` one line | the table, a local walkthrough (launch specify, review in a second session, relaunch) |
| Z5 records | its own ADR (D-A96-ADR (b)), `docs/adr/README.md`, the task model's design | the decision blocks; the index row |

**Z0 comes first:** confinement without a launcher and a hand-back turns every stage end into the owner's relaunch
and relay, the cost the practice shows him refusing. Then Z1: Z2 and Z3 read the pinned stage. The stage table lives once, beside `take`; the pipeline's table is
rendered from it.

## 9. What stays out

- Scheduling and retries — the orchestrator's (the launch layer, [launch-and-routing](work-orchestration/launch-and-routing.md)); but that a next stage *can* be
  launched and its report taken back without the owner is this design's precondition (Z0).
- Competition — several producers, one judge — is a hypothesis for peira with its bar written first, not a design
  commitment: it was never tried.
- The selection itself — which tasks are marked for an agent. Readiness (task-model §3.3) is its natural judge; this
  block reads the mark, it does not set it.
- Credentials — the environment's; a run never asks for or stores one.
- An agent merging — a change of ADR 0029/D09, not decided here.

## 10. Open

| Code | Question | Options | Leaning |
|---|---|---|---|
| D-A96-STAGES | the stage table of §4 | (a) as written; (b) without spec review — the owner always approves | (a): most medium tasks carry no decision, so an agent review spares the owner a round |
| D-A96-PIN | where the pinned stage is kept | (a) in the lease's holder file (`park`), beside holder and machine; (b) a new run record per session | (a): the lease is already the only session-keyed record and is released when the athlos parks |
| D-A96-STATUS | how *open*, *in review*, *supervision* and *marked for an agent* map to akmon | (a) add `review` to the model's statuses and keep *supervision* and the agent mark as labels the resource names in `.akmon.toml`; (b) labels only, statuses unchanged | (a): review is a state every tracker the model targets has, and a label alone cannot gate a transition |
| D-A96-APPROVE | who sets `accepted` | (a) an agent, for a specification with no unaccepted block and no open marker (§5); (b) a person always | no evidence either way — no agent ever accepted a specification; the owner's call |
| D-A96-CONFINE | whom the one-stage rule binds | (a) every session pinned to a task, attended or not; (b) autonomous runs only; (c) autonomous runs, opt-in for attended | the practice leans to (b) or (c): the owner kept working in one session when a new one meant his relaunch; the owner's call |
| D-A96-RESUME | after a mid-stage question is answered | (a) the same session resumes; (b) a fresh session from the brief and the addendum | open: practice reused the implementer and also rejected leaks; no comparison |
| D-A96-STOP | how a stage's end stops the session | (a) deny every later call on every harness, ending the session where a probe shows a harness can; (b) only a reminder in the pipeline | (a): a rule resting on the model's discipline is the one this block exists to replace |
| D-A96-ADR | where the decision is recorded | decided **(b)**: its own thematic ADR, its own design (this file), its own specification and task | — |

## 11. Next

1. The owner answers §10.
2. The specification `docs/specs/staged-task-run.spec.md`: requirements for take (§3–§4), the
   confinement (§6), the approval (§5) and the review exits (§7), each scenario naming its test; its own ADR with
   it.
3. Athloses by zone, Z1 first.
