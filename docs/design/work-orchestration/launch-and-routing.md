# B1 — Launch and routing

> Block of the [work-orchestration track](README.md) · ergon **A85** · specification
> [launch-and-routing.spec.md](../../specs/work-orchestration/launch-and-routing.spec.md) · decisions: [ADR 0034](../../adr/0034-work-orchestration.md)
> D01, D02 (the dispatch, the decision point), D09 (one launch layer), D12 (live-session messaging).

## 1. The problem

Free routing between harnesses and models needs three things that do not yet exist together: a
declared entry for a (carrier, model, effort) choice, one place that starts a carrier, and an evaluation
row for every call so the choice can be judged later. Today the second opinion starts carriers with
its own grammar, the worktree's dispatch table re-implements that grammar and disagrees with it, and
nothing records what a call cost or how it turned out.

The owner also asked that a piece of work be passed to another session, harness or model and its answer
come back, tied to the work style and to the worktree. The router that decides who may receive what is
this block; the brief and the report it carries are [B2](sessions-and-checkpoints.md).

## 2. Current truth — the delta base

| Fact | Owner today | Where |
|---|---|---|
| a carrier is a provider row (`claude`, `codex`, `qwen`, `opencode`, `pi`; open list) with `model_flag`, `models`, `efforts`, `report_dir`; a local overlay adds rows and models | ADR 0024/D12, D15; ADR 0030/D02 | `tools/model_routing/registry.json` → `providers`; `routing.provider_row` |
| a target is spelled `carrier:model@effort`, split at the last `@`; an unknown level is refused | ADR 0024/D17 | `common/model_ref.split_model_effort`, `routing.check_effort` |
| a model alias resolves locally to a concrete id; `default` pins no model | ADR 0024/D16 | `routing.resolve_opinion_model`, `models --refresh` |
| the headless, read-only argv of each carrier | ADR 0024/D14 | `routing.opinion_command`, used by `second_opinion.py` |
| every in-harness delegation is logged outside the model's context | the delegation-log hook | `hooks/delegation-log.py`; `stats.py` aggregates it |
| the work styles and what each lets an agent do; the actor matrix | ADR 0031/D02, D07 | `common/work_style.py`, `common/access_matrix.json` |
| park, resume, the lease of a held unit, worktree jobs and the squash carry | ADR 0028, ADR 0029/D09 | `tools/park/park.py` |
| a dispatch table and four selection modes — **in the worktree only, with its own copy of the target grammar** | A85.1 (reopened from A83.1) | `tools/model_routing/dispatch.py` (to be re-based, §3.1) |

## 3. The design

### 3.1 One launch layer, many consumers

**Accepted:** [ADR 0034/D09](../../adr/0034-work-orchestration.md#d09--one-launch-layer-serves-every-process-that-starts-another-carrier).
The second opinion is the first process that starts another carrier; it will not be the last — a
data-collection run over several models, a measurement probe and a delegated athlos all need the same
thing. So the facts the second opinion already owns become **one layer**, and every consumer calls it:

| Fact | One owner | Consumers |
|---|---|---|
| the provider row, with the local overlay | `routing.provider_row` | second opinion, dispatch, fan-out, probe |
| the target grammar | `common/model_ref.split_model_effort` (shared with verify, which imports no routing module) | same, and verify |
| the effort check | `routing.check_effort` | same |
| alias and `default` resolution | `routing.resolve_opinion_model` | same |
| the argv of a carrier for a mode (`read-only`, `write-in-worktree`) | `routing.carrier_command` (today's `opinion_command`, generalized) | same |
| the run: spawn, time-out, capture the report, read back which model served | `tools/model_routing/launch.py` (new; the second opinion's runner, moved) | same |

What moves out of the worktree's `dispatch.py`: `parse_target` and `provider_refusal`, which
re-implement the grammar and the provider check and already disagree with it (`codex:sol@bogus` is
accepted there and refused by the second opinion; `codex:default@high` is the opposite). The JavaScript
twin moves the same way ([ADR 0020](../../adr/0020-node-consumers-js-implementation.md)).

**A write-capable launch runs only in a worktree.** A read-only launch may run against the checkout; a
launch that may write runs in a job worktree ([ADR 0029/D09](../../adr/0029-ergon-athlos-step-one-method-of-work.md))
under its lease, and the actor's access matrix travels with it ([ADR 0031/D07](../../adr/0031-work-styles-delegating-and-controlling.md)).
A carrier that cannot be fenced to the worktree is offered read-only, and the gap is stated, never
papered over ([agent-harness profile](../../../profiles/agent-harness.md)).
A provider row declares its fence as `write_fence` (D-A85-WRITE-FENCE (a)): a non-empty list of non-empty
strings, the whole argv the carrier is started with where it may write, taking the model, the effort and the
prompt as the read-only argv does. A row with none is offered read-only; `verify` checks the key's shape in a
project or local row. No shipped row declares one yet: a carrier's fence is added after its probe.

### 3.2 A dispatch, and choosing one

**Accepted:** [ADR 0034/D01](../../adr/0034-work-orchestration.md#d01--the-declared-carrier-model-entry-is-a-dispatch).
A **dispatch** is a declared entry: operation, role, `carrier:model@effort`, and constraints
(write-capable, data class, recipient class). Entries are layered shipped → project → local, the
stronger layer winning for the same operation and role. The target in an entry is validated by the launch
layer, so a dispatch can never name what the second opinion would refuse.

Four modes, the default the first: **off** (today's behaviour exactly), **named** (an id), **explicit**
(`carrier:model@effort`, as the second opinion accepts it), **auto** (measured rows rank the eligible
dispatches; `auto` narrows and never widens; a stale or missing fact is a typed *no-route*). A dispatch
that leaves the session's own carrier is **disclosed** with one line of reason.

`auto` is where the decision module plugs in: "which dispatch for this work item" is the decision point
`route.dispatch` ([B4](decision-module.md)), whose rule is the declared order, so a project that never
trains it keeps the declared behaviour.

### 3.3 Routing a work item to a target, and the return

Passing a task to another session is the same act as passing it to another model: a **work item**
(operation, role, brief, the paths it may touch) goes to a **target**, and an **answer** comes back. The
style decides which targets an agent may use on its own:

| Target | What carries the brief | What carries the answer | delegating | controlling | autonomous |
|---|---|---|---|---|---|
| **subagent** (same harness) | the harness's agent call | the subagent's report; the delegation log | the agent sends | the agent sends mechanical steps only (ADR 0031/D06) | the agent sends |
| **headless carrier** (another harness or model, §3.1) | the launch layer; the brief file ([B2](sessions-and-checkpoints.md)) | the report file in the carrier's `report_dir`; the evaluation row | the agent sends | the agent **recommends**; the developer confirms the send | the agent sends |
| **live session** (another open session) | a session message, where the harness has one | the answer file under the round record | the agent sends, after the probe below | the agent sends **only on the developer's confirmation** | not used — no developer to read it |
| **developer-started session** | the whole prompt printed in chat (ADR 0031/D05) | `answers/<session>.md` (ADR 0031/D09) | — | the default for a stage | — |

- **One return shape.** Whatever the target, the answer lands as a file the orchestrator reads — the
  report, or `answers/<session>.md` — and one evaluation row (§3.4) names the call. The orchestrator never
  relies on the answer staying in its context.
- **A read-only stage returns through the launch layer** (D-TRUNK-OUTPUT (a)). A carrier that may not write — pi
  exposes only read tools — ends its answer with one bounded block, the report's sections and the checkpoint's
  fields, between fixed fence lines the brief names. The launch layer parses it and writes the report and the
  stage's checkpoint itself; a missing or malformed block is a typed error naming what is missing, and the raw
  answer is kept beside it.
  The three fixed lines are `launch.block` in `tools/model_routing/agents.json` — the opening line, the line
  between the report and the checkpoint, and the closing line (D-A85-STAGE-BLOCK (a)); the brief prints
  them to the stage later (A83.2).
- **Live-session messaging is a carrier and is measured before it is relied on**
  ([ADR 0034/D12](../../adr/0034-work-orchestration.md#d12--live-session-messaging-is-a-measured-carrier-a-hand-over-is-a-checkpoint-and-a-report)).
  Claude Code lists local sessions and delivers a message to them; nothing is recorded yet for Codex, Qwen
  Code, opencode or pi. The probe goes to `meta/MEASUREMENTS.md`, and a harness without a measured carrier
  falls back to the printed prompt, the gap stated. A hand-over to a live session carries
  [B2](sessions-and-checkpoints.md)'s checkpoint and returns a report.
- **Write-capable work returns as a branch.** A target that writes works in its job worktree and returns a
  commit on its `_aitna/` branch; the carry into the owner's branch is the squash the guardrail already
  prescribes. The router does not invent a second carry.
- **The lease holds the unit.** A work item sent to a live or headless target takes the lease of its
  athlos (ADR 0028), so two sessions never hold one unit.

### 3.4 Evaluation and outcome rows

Every routed call appends one **evaluation row** to `<dev root>/.local/dispatch-evaluations.jsonl`:
`call_id · operation · role · target kind · carrier · model · effort · tokens · context_bytes · wall_ms`,
with `model = unknown` when the carrier's own report does not name the model that served. The row is
appended, never edited, and carries **no timestamp** — the order of the rows is the timeline.

The outcome is usually known later: the gate runs after the call, the owner corrects the next morning. So
the label is a **separate row** with the same `call_id`:
`call_id · outcome (passed | failed | partial | unknown) · label_source (owner | gate | delegate | unlabelled)`
([ADR 0034/D08](../../adr/0034-work-orchestration.md#d08--a-routed-calls-outcome-says-who-labelled-it)):
the delegate's own verdict is allowed and marked. Joining by `call_id`, not by time, is what the other
project's journal lacked: its state hash was meant as a join key and nothing joined on it.

An evaluation row is not a measurement: a score on a graded suite stays with `tools/model_profile/` and
its one ledger ([ADR 0030](../../adr/0030-models-are-measured-by-one-method-and-ranked-per-role.md)).

## 4. Grounds for the load-bearing choices

**One launch layer.** Two copies of the target grammar disagreed within one day of the second copy being
written. *Rejected:* each consumer parsing its own target — every new consumer is another copy. *Reopened
by:* a consumer whose carrier cannot be described by a provider row.

**A dispatch is the unit, not a model.** The same model id answers differently under two carriers (the
score key carries the scaffold for this reason, ADR 0030/D01). *Rejected:* ranking models and attaching the
carrier as metadata.

**Automatic selection only narrows; a stale fact is a typed no-route; a substitution is disclosed; the
switch is off by default.** Each turns a measurement into a choice without ever turning it into a
permission, and each keeps the owner able to see which mind did the work. *Reopened by:* nothing in the
standard — these are rules, not parameters.

**One return shape.** An answer that lives only in a session's context is lost at the next compaction.
*Rejected:* returning answers through the chat.

**Live messaging is measured first.** One harness has shown the carrier; parity across harnesses is not
claimed without a probe (the agent-harness profile). *Rejected:* designing on the one harness and assuming
the rest.

## 5. Decisions taken

| Code | The owner's answer | Where |
|---|---|---|
| **D-A83-MERGE** | (a) one launch layer; other routed processes, such as a data-collection run over several models, use it too | ADR 0034/D09 |
| **D-DISPATCH-NAME**, **D-DISPATCH-HOME**, **D-EVAL-SCOPE** | as recorded | ADR 0034/D01, D08 |
| **D-TRUNK-OUTPUT** | (a) a read-only stage prints one bounded block; the launch layer writes its report and checkpoint; a malformed block is a typed error, the raw answer kept | ADR 0034/D09 |
| **D-A85-VERIFY-SPLIT** | (a) the grammar lives in a shared module, `common/model_ref`, that the launch layer and verify both import — one owner, no exception to R1.5, verify still imports no routing module | R1.5, §3 |
| **D-A85-WRITE-FENCE** | (a) a provider row's `write_fence` is the whole argv of a write launch, a non-empty list of non-empty strings; `verify` checks it before the carry | §3, the provider row |
| **D-A85-STAGE-BLOCK** | (a) the stage block is three fixed lines, as built; the brief prints them in A83.2 | §3, `launch.block` in agents.json |
| **D-ORCH-MESSAGING** | live-session messaging inside the track, after its probe; the printed prompt until then | ADR 0034/D12; the probe is the A85.3 step |

## 6. Open

None in this block. The live-session probe for each harness other than Claude Code is work, not a choice,
and is recorded as its `MEASUREMENTS.md` row when run.

## 7. Resume point

**Written:** this design; the [specification](../../specs/work-orchestration/launch-and-routing.spec.md); ADR 0034 D01, D08, D09, D12.

**Built:** A85.1 and A85.2 — the launch layer, with the target grammar in `common/model_ref`; a write launch
only in a job worktree under its lease with a declared write fence (none shipped yet); the report file; the stage
block; the evaluation rows.

**Not verified:** every scenario of the specification is *specified*, not green; live-session messaging
outside Claude Code is unmeasured; the live run (A83.2); no carrier's write fence is probed.
