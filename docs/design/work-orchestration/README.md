# Work orchestration — the track

> **Status: design of a track.** One problem, split into **blocks**; each block has its own design,
> its own specification (what must hold when it lands, each scenario naming its test) and its own
> ergon with its plan. This file owns only what is shared: the problem, the blocks and their order,
> the contracts that pass between blocks, the roles, and the trunk. The decisions are
> [ADR 0034](../../adr/0034-work-orchestration.md).

## The problem

The owner's words, widened in three steps:

1. *Free routing between harnesses and models — by predeclared routes and by a choice inside the
   orchestrating session; local accumulation of the evaluations of those calls; a decision module on
   top, universal, with material that accumulates for the user or the project.*
2. *One track — the orchestration of work by different tools: passing a task to another session,
   harness or model and getting the answer back, tied to the work style and to the worktree.*
3. *The orchestrator must know where and what is happening — collecting, from the checkpoints of its
   sessions and sub-agents, where they work and what they changed — and everything a piece of work
   produced across harnesses, sessions, athloses and worktrees must be gathered into one working
   branch and never lost.*

## The blocks

| Block | Ergon | Design | Specification | Needs |
|---|---|---|---|---|
| **B1 launch and routing** — one launch layer, dispatches, targets by style, live-session messaging, evaluation rows | A85 | [launch-and-routing](launch-and-routing.md) | [spec](../../specs/work-orchestration/launch-and-routing.spec.md) | — |
| **B2 sessions and checkpoints** — the session checkpoint, its return after compaction, the move to another harness or model, the stage brief and the report | A86 | [sessions-and-checkpoints](sessions-and-checkpoints.md) | [spec](../../specs/work-orchestration/sessions-and-checkpoints.spec.md) | — |
| **B3 the plan view** — the roadmap (the backlog's graph, trunk, frontier, focus line) and the ergon roll-up (athloses, branches, worktrees, sessions, checkpoints, changed paths), and the gather into one working branch; one read-only tool, no model | A50 (the roadmap, widened) | [plan-view](plan-view.md) | [spec](../../specs/work-orchestration/plan-view.spec.md) | B2's checkpoint header |
| **B4 the decision module** — veta, its own repository (ADR 0034/D20); akmon keeps its host adapter, its points and its store paths | A88 | [decision-module](decision-module.md) (to be reduced to the host part) | [spec](../../specs/work-orchestration/decision-module.spec.md) | B1's evaluation rows |
| **B5 the specification — its lifecycle (explore → specify → review → implement → verify → land → merge), its scale, its notation and its shipped check** | A89 | [spec-notation](spec-notation.md) | [spec](../../specs/work-orchestration/spec-notation.spec.md) | — |
| **B6 the pilot tool** — the offline input contract for a paired measurement, both halves | A90 | [pilot-tool](pilot-tool.md) | [spec](../../specs/work-orchestration/pilot-tool.spec.md) | B1's launch layer |
| **B7 development efficiency** — every package of the other project's concept, adopted | A91 | [dev-efficiency](dev-efficiency.md) | [spec](../../specs/work-orchestration/dev-efficiency.spec.md) | B2, B4 |
| **B8 peira — hypotheses tried before a design: a claim, a bar before the first measurement, a verdict kept even when it is no; three forms by scale; new projects start in the lemnos** | A92 | [peira](peira.md) | [spec](../../specs/work-orchestration/peira.spec.md) | B5's carriers (A89.2) |
| **B9 places of work — everything an agent writes is inside the project; one writer works in the current tree, several have a worktree each; a guard denies a write outside and names the place** | A98 | [places-of-work](places-of-work.md) | [spec](../../specs/work-orchestration/places-of-work.spec.md) | A85.6 (the same `route`) |
| **B9 the task model** — one record and one description contract over any tracker (local, GitHub, later GitLab and Jira); readiness judged before a task is taken; a task's events read back as outcomes | A94 | [task-model](task-model.md) | [spec](../../specs/work-orchestration/task-model.spec.md) | B1's evaluation rows, B4's points, B5's specification |
| the decision points' tuning on real material | A84 | — | — | B4 |

The track's own ergon is **A83**: it owns this file, the order of the blocks, and the other
project's cleanup (a script that project's owner runs).

## The contracts between blocks

Five records pass between blocks. Each has one owner; the others read it.

| Record | What it is | Owner | Read by |
|---|---|---|---|
| **work item / brief** | what one session or delegate is asked to do — one task contract: goal, sources, scope with the path of its checkpoint, out of scope, working shape, decided, open with defaults, do, done when (the accept-when ids, gates as command → result), the report contract ([sessions-and-checkpoints](sessions-and-checkpoints.md) §3.7) | B2 | B1 (carries it to the target), B3 |
| **checkpoint** | one per session: where it works (repository, worktree, branch, harness, model, session id, role, style, parent), what it changed (paths, commits, uncommitted), decisions with their codes, open questions, the next step, the continuation prompt | B2 | B1 (hand-over), B3 (the roll-up), the next session |
| **report** | the return of a stage or a delegate: what changed, the accept-when criteria with their status and tests, decisions taken, out-of-scope findings with a proposed route, gates with exit codes, the commit | B2 | the orchestrator, B3, B4 (labels) |
| **evaluation row** | one per routed call: target, carrier, model, effort, cost; outcome rows label it later by `call_id` | B1 | B4, B3 |
| **roll-up** | generated by code, never stored: an ergon's athloses × branches × worktrees × leases × sessions × checkpoints × changed paths × carried-or-not | B3 | the orchestrator, the owner |

## The roles — what each does and never does

Carried from a long-running orchestration in another project, where one head session drove some
twenty stages, each in a fresh session, through a single plan:

| Role | Does | Never does |
|---|---|---|
| **orchestrator** (the head) | keeps the plan and its accept-when per unit; writes a brief per stage; verifies a returned report against the accept-when; routes every out-of-scope finding to a later stage, a separate task, or a reasoned rejection; reads the roll-up | edits the code of a stage; watches a stage session; decides a math or data-shape choice the owner has not answered |
| **stage** (an engineer session or delegate) | reads its brief; works inside its scope, autonomously for choices inside the spec; keeps its own checkpoint; writes its report; stops on a choice outside the spec | re-decides a decided point; widens its scope; carries its branch into the owner's |
| **review** (another model or harness) | reads a fixed pack; returns findings | edits; approves on the owner's behalf |

**Autonomy is per stage, bounded by the brief.** What the brief decides is not re-decided; a
choice inside the spec is taken and listed in the report; a choice outside it stops the stage.

**Two stages run in parallel** when their owned paths are disjoint and each holds its own worktree
and lease. The roll-up (B3) shows an overlap before it becomes a conflict.

**Several lines at once** — an orchestrator, a head for each task, implementers on any harness — are described in
[parallel-lines](parallel-lines.md), a draft on trial.

## The trunk

The track's acceptance condition at its coarsest scale, met by the first athloses of B1, B2 and B3
together:

> From an orchestrating session, a brief and the head's checkpoint are written; one read-only stage
> runs on another harness and model (`pi:<model>@high`, `codex:sol`); the stage writes its own
> checkpoint and its report; the evaluation row is appended; and the roll-up of the ergon lists that
> session — its harness, its model, where it worked and what it changed.

Order: **A89.1** (the shipped specification check, D-A89-FIRST (a)) → **A85.1–A85.2** ∥ **A86.1** (one launch layer, a live launch; the session checkpoint, the brief, the report) → **A50.1** (the roll-up view) → the trunk run **A83.2**, whose specification is [trunk.spec.md](../../specs/work-orchestration/trunk.spec.md) → then the branches: B1's targets and messaging, B2's compaction return, B3's gather, B4, B5, B6, B7, B8.

## Decisions

**How the track is run:** the head session of A83 is the orchestrator; each block is an ergon it
drives through briefs, checkpoints and reports, and every component is tried on the track itself
before it ships.

Accepted: [ADR 0034](../../adr/0034-work-orchestration.md) D01–D23 (the dispatch, the decision
point, the levels of the material, the bundle, the pilot tool, the outcome labels, one launch layer,
several deciders, the review cycle, live-session messaging, the separable decision module, the session
checkpoint in the work layer, the plan view, the adoption of the development-efficiency concept, the
specification's carriers and scale, peira, the delivery ladder, the dependent session), [ADR 0035](../../adr/0035-lemnos-the-general-repository.md) (lemnos, where a
new project starts) and
[ADR 0023/D08](../../adr/0023-project-documents-layout.md) (a specification beside its design, checked; it covers the stage, the step ids, derived state and landing) and
[ADR 0029/D13](../../adr/0029-ergon-athlos-step-one-method-of-work.md) (places of work, one writer to a tree) and D14 (the work branch and the integration branch). Open: listed in each block's design under *Open*, and gathered in the track's ergon.

## 6. Development efficiency — what akmon adopts from the other project's concept

The other project's development-efficiency concept is a draft about making development with agents
cheaper in owner attention, wall time and tokens. Its packages, against what akmon already has:

| Package | What akmon has | Where it lands |
|---|---|---|
| session lifecycle: checkpoint before compaction, a short resume brief, a handoff inbox | park and resume (ADR 0028) keyed by ergon; no session checkpoint; no compaction hook that returns one | **B2** |
| orchestrator and zone sessions, every finding routed | the controlling style's stage rounds (ADR 0031/D09), the gate-pack audit; no accept-when per unit, no finding route | **B2** (brief, report) and **B4** (`finding.route`) |
| when to delegate, a report contract, delta re-review | delegation is the default (AGENTS.md); task kinds and tiers (MODEL.md) | **B7** — the delegation default narrowed as the concept proposes (D-A91-ADOPT (b)); AGENTS.md changes with it |
| test rules: a new test only for a new branch or contract; public API only | "a behaviour change ships with a test"; no reach rule | **B7**, and points `tests.pins_contract`, `tests.private_reach` in B4 |
| test loop: tiers, timeouts, a proof that a test fails without the change instead of `git stash` | one runner, no tiers, no proof tool | **B7**, with the guardrail that denies `git stash` (D-A91-ADOPT (b)) |
| test pruning by coverage overlap | none | B7, after akmon's own suite is measured |
| starting context without duplicated rules | the always-loaded ratchet and the audience split (ADR 0033) | A49 — the counter exists, the cleanup is the gap |
| an external skill catalog: pinned, licensed, opt-in | none | B7, low |
| data-first argument order | `rules/code.md` § API shape | B7: the checker that enforces it |

**Why it matters for the decision module:** its repeated small judgements are decision points
(B4 §first points), and its evidence — compactions, interrupts, relayed reports, test runs per
session — is exactly the material a review cycle learns from. Its numbers are not reproducible from
the draft, so akmon re-measures them from its own sessions before relying on any of them.
