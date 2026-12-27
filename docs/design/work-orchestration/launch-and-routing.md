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
| **live session** (another open session, or one started for the work) | the channel ladder, §3.5 | the report file the brief names | the agent sends to an enrolled peer | the agent sends **only on the developer's confirmation** | not used — no developer to read it |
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
- **A live session is reached through a ladder of channels**, §3.5
  ([ADR 0034/D22](../../adr/0034-work-orchestration.md#d22--delivery-is-a-ladder-of-channels-apart-from-control)).
  A hand-over to a live session carries [B2](sessions-and-checkpoints.md)'s checkpoint and returns a report.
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

### 3.5 Live sessions: control and delivery

**Accepted:** [ADR 0034/D22](../../adr/0034-work-orchestration.md#d22--delivery-is-a-ladder-of-channels-apart-from-control).

| | Control — `tools/model_routing/route.py` | Delivery — `tools/model_routing/delivery.py` |
|---|---|---|
| owns | peers, assignments, the style's permission, states, acceptance | channel adapters, their order and bounds, the peer's input state |
| is asked | send this brief to this peer; how does it stand; accept it | carry this line to this endpoint |
| answers | the assignment's state, read from files | `sent`, `handed` (the agent or the developer must act), `deferred`, `unavailable` |
| never | names a terminal, a session id or a channel option | reads a brief, a report or a diff; decides who may receive work |

**The ladder**, from data (`tools/model_routing/delivery.json`), highest rung first:

| Rung | Channel | How it sends | State before the send | Measured |
|---|---|---|---|---|
| 1 native | Claude Code to Claude Code | a tool of the model, so the command prints the exact message and the name to send it to (`handed`), the agent sends it and records it with `route sent` | the harness queues it | M268 |
| 2 wrapper | herdr | `hc get`, then `hc send <name> <line>`, with `--if idle` for an idle session | typed only between two turns: the session is `idle`, or `done` (a finished turn nobody has looked at, which `--if` cannot name); a busy or blocked one is deferred | M265, M267, M270 |
| 3 inbox | a file in the peer's inbox folder | an atomic write; the peer reads it if it was started to wait for work | none needed | by its own test |
| 4 manual | the developer | the line is printed to be pasted (`handed`) | none needed | — |

A peer's enrolment lists the rungs it has; 4 is always there. tmux and the native channels of Codex and Qwen Code
join the table with their probes. A send takes the highest rung, skips an unavailable one, and stays `deferred`
while the peer is busy, for the rung's bound. With no acknowledgement within the bound the next `route send` of the
same assignment goes one rung down.

**The assignment** is one JSON file in `<dev root>/.local/route/assignments/<id>.json` of the main checkout, so every
worktree sees it: id, peer, brief, report, worktree, incarnation, the sends (channel and result), state. Peers are in
`<dev root>/.local/route/peers.json`. The line that is sent is always the same: *read this brief, carry it out, and
write the report it names*, with the id and the incarnation.

- **Acknowledgement:** the peer's first act is the report file with `ACK <id> <incarnation>` as its first line.
- **Completion:** the report's last line is `=== REPORT READY <id> ===`. Between the two lines the report follows B2's
  contract, and the check of B2 reads it without them.
- **States**, computed from the files on every read: `ready` → `sent` → `unknown` (no acknowledgement within the
  bound) → `working` (acknowledged) → `reported` → `accepted` or `returned` with a numbered remarks file, at most two
  rounds. A report with another id or incarnation is named and ignored.
- **No second writer:** a repeated send keeps the id and the incarnation, and the line tells a peer that already
  acknowledged them to do nothing. Another peer takes the assignment only after `route release`, which states that the
  first one has stopped.

**Starting a session.** `route open --harness <h> --worktree <path>` starts one in a herdr terminal and enrols it. A
session may stop at a question of its harness — trust this folder, review these hooks (M267): the command says so and
names the terminal, and the developer answers it. akmon never answers it and never passes a flag that skips it.

**Style.** Delegating: the agent sends to an enrolled peer by itself. Controlling: the send prints what it would do and
needs `--confirmed`, given on the developer's word. Autonomous: refused. Work that writes names a job worktree under a
live lease, as every write launch does (§3.1).

**Waiting.** The head waits in the background or in short pieces, since a session held by a foreground wait may not
hear a message until the wait ends (task N21): `route wait <id>` reads the files and returns on a change or at its
bound.

### 3.6 The dependent session

**Accepted:** [ADR 0034/D23](../../adr/0034-work-orchestration.md#d23--a-dependent-session-keeps-its-context-runs-its-own-subagents-and-stays-the-developers-to-steer).
**Built** (task C256), and run live on Claude Code and Qwen Code (M276).

| | Subagent | Dependent session |
|---|---|---|
| Context between tasks | none | kept until it is cleared |
| The developer sees it and steps in | depends on the harness, often hard | yes, an ordinary terminal |
| Model | the harness's own provider | any provider |
| Fits | one short step | a series of related tasks, an implementation in portions |

**The card** is `<dev root>/.local/route/cards/<peer>.md` of the main checkout: at most 40 lines of standing remarks,
such as "before the report, run the command once on a real file and show its whole output". The head writes it, by
hand, when a returned report shows a kind of defect that can come back. When the file exists the sent line names it
beside the brief. It holds no task state and no decision: those stay in the brief and the project's records.

**Subagents.** The brief says whether they are allowed; allowed is the default. The report's section *Decisions*
names each: the kind of work, the model, what it returned. A peer uses the akmon delegates when they are installed
for its harness in its folder; without them it uses the harness's own subagents, and the report says so.

**The fill** is read from the harness's own record, never from the screen: the tokens of the last model call and the
window's size (M272). The record is the one that holds the last assignment's id. When none is found the fill is
*unknown*, and the head compacts nothing by itself.

| Next assignment | Fill | Act | Who decides |
|---|---|---|---|
| the same ergon | under the threshold | go on | — |
| the same ergon | past it | compact | the head; the developer when they may have written there |
| another ergon | any | clear | the developer, each time |

The threshold is data: 200,000 tokens or 60% of the window, whichever is less. It is a **starting estimate**, not a
measurement; the first ten uses are recorded and it is set again from them.

**The commands.** `route care <peer> [--next <brief>]` prints the fill, the advice and its reason, and changes nothing.
`route compact <peer>` and `route clear <peer> --confirmed` send the harness's own command, which is data
(`/compact`, `/compress`, `/clear`), through delivery. Both refuse while the peer has an open assignment, is busy or
is blocked, and a harness whose command was not probed (Codex) gets it printed for the developer. The enrolment
survives both (M271). After the act the command reads the record again and says whether the fill went down.

**Whether the developer wrote there.** The wrapper counts the turns, not their author. Control keeps the count at
acceptance and compares it before the next act; a higher count means *perhaps*, and no count at all means the same.
The certain sign is the report's line `From the developer: …`, one for each instruction, or `none`; the sent line
asks for it.

**First use, C251.** A Qwen Code session took the task in three portions. Every first delivery had green tests and a
defect that the head's own run found, so each portion was returned once. Its context grew to 445,811 of 1,046,528
tokens with no compaction (M272).

**Limits known from the live run.** Right after a clear the kept turn count can be one behind, since the wrapper counts
the clear's own turn a moment later; a `compact` then asks for the developer's word and names the count, not the clear.
It asks either way, because the fill is unknown, and the next acceptance keeps the right count. The count also rises by
more than the head's own sends, so only a comparison between an acceptance and the next act means anything.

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

**A channel is measured first.** Parity across harnesses is not claimed without a probe (the agent-harness
profile). *Rejected:* designing on the one harness and assuming the rest.

**Delivery apart from control.** A new channel is one adapter and one row of data, and the rules of who may send and
when work is accepted stay in one place. The files are the record because a channel's own signal can be early or
lost (M266).

## 5. Decisions taken

| Code | The owner's answer | Where |
|---|---|---|
| **D-A83-MERGE** | (a) one launch layer; other routed processes, such as a data-collection run over several models, use it too | ADR 0034/D09 |
| **D-DISPATCH-NAME**, **D-DISPATCH-HOME**, **D-EVAL-SCOPE** | as recorded | ADR 0034/D01, D08 |
| **D-TRUNK-OUTPUT** | (a) a read-only stage prints one bounded block; the launch layer writes its report and checkpoint; a malformed block is a typed error, the raw answer kept | ADR 0034/D09 |
| **D-A85-VERIFY-SPLIT** | (a) the grammar lives in a shared module, `common/model_ref`, that the launch layer and verify both import — one owner, no exception to R1.5, verify still imports no routing module | R1.5, §3 |
| **D-A85-WRITE-FENCE** | (a) a provider row's `write_fence` is the whole argv of a write launch, a non-empty list of non-empty strings; `verify` checks it before the carry | §3, the provider row |
| **D-A85-STAGE-BLOCK** | (a) the stage block is three fixed lines, as built; the brief prints them in A83.2 | §3, `launch.block` in agents.json |
| **D-ORCH-MESSAGING** | live-session messaging inside the track, after its probe; the printed prompt until then | ADR 0034/D12 |
| **D-C213-CHANNELS** | delivery and control are two modules; the channels escalate to a manual send | ADR 0034/D22, §3.5 |
| **D-C213-DEPENDENT** | (a) the dependent session with its own subagents, a card, and the developer's word above the brief | ADR 0034/D23, §3.6 |
| **D-C213-REFRESH** | (c) the head compacts between assignments by itself; it clears only with the developer's consent | ADR 0034/D23, §3.6 |

## 6. Open

None in this block. The probe of another channel — tmux, the native channels of Codex and Qwen Code — is work, not a
choice, and is recorded as its `MEASUREMENTS.md` row when run.

## 7. Resume point

**Written:** this design; the [specification](../../specs/work-orchestration/launch-and-routing.spec.md); ADR 0034 D01, D08, D09, D12, D22.

**Built:** A85.1 and A85.2 — the launch layer, with the target grammar in `common/model_ref`; a write launch
only in a job worktree under its lease with a declared write fence (none shipped yet); the report file; the stage
block; the evaluation rows.

**Not verified:** every scenario of the specification is *specified*, not green; live-session delivery
is measured once per harness (M265 to M268) and not yet built; the live run (A83.2); no carrier's write fence is probed.
