# 0034 — Work orchestration: routing work to carriers, models and sessions, and learning from the return

- **Status:** Accepted for **D01–D23**. The owner answered each code in session under task A83:
  D-DISPATCH-NAME (a), D-DECISION-NAME (a), D-DECISION-SCOPE (b), D-DECISION-EXTERNAL (a),
  D-PILOT-TOOL (a), D-PILOT-RETURN (b), D-EVAL-SCOPE (b), D-A83-MERGE (a), D-A83-DECIDERS (b),
  D-A83-LEARN (b), D-A83-TRUNK (a), D-A83-A58 (a), D-A83-GATEWAY (a), D-TRUNK-OUTPUT (a) (D09), D-ORCH-STORE (a), D-ORCH-MESSAGING (a), D-ORCH-AUTO-VERIFY (c), D-B2-HOME (b),
  D-B2-NAMES (a), D-B2-PRECOMPACT (a), D-B3-TOOL (a), D-B3-WORKING-BRANCH (a), D-A91-ADOPT (b), the
  owner's direction that the decision module is a separable module (D13) with D-DM-HOME (a), D-DM-TWIN (b),
  D-DM-NAME (a), D-DM-LEVELS (b), D-DM-LAYOUT (a) and D-DM-USERPATH (a) (D04, D13), and D-ORCH-ADR-HOME (a), which moved these
  blocks here from ADR 0030, where they had been drafted and never committed; D-A89-CARRIER (a) and
  D-A89-SCALE (a) (D17); D-HYP-NAME (a), D-HYP-FORMS (a), D-HYP-MATERIALS (a) and D-HYP-PARK (a) (D18); D-BRIEF-SHAPE (a) and
  D-BRIEF-TRACKER (a) (D14, amended); D-DM-PROMOTE-TEST (a), D-DM-NUMERIC-TEST (a),
  D-DM-THRESHOLD-TEST (a), D-DM-REFIT-TEST (a) and D-DM-CALIBRATION-GUARD (a) (D19); D-VETA-SCOPE (a), D-VETA-HISTORY (a), D-VETA-NAMES (a), D-VETA-DEP (b), D-VETA-D20 (D20); D-A89-3-GROUND-L5 (a), D-A89-3-GROUND-L6 (a) (D21); the answer to D-C213-CHANNELS: delivery apart from control, the channels escalating to a manual send (D22); D-C213-DEPENDENT (a), D-C213-REFRESH (c) (D23). The shapes stay design
  until they land; these blocks fix the choice and its reason.
- **Owner:** akuminov@gmail.com
- **Amends:** [0030/D04](0030-models-are-measured-by-one-method-and-ranked-per-role.md) (one bounded
  sentence: the decision module's material, D04 below).
- **Extends:** [0024](0024-second-opinion-by-model-priors.md) (the provider table, the target grammar,
  alias resolution — now one launch layer, D09) · [0030](0030-models-are-measured-by-one-method-and-ranked-per-role.md)
  (one measurement ledger, which this record does not duplicate) · [0031](0031-work-styles-delegating-and-controlling.md)
  (the work styles decide who may send work where).
- **Design:** [the track](../design/work-orchestration/README.md) and its blocks.

## Context

akmon could start another carrier in exactly one place — the second opinion — and nothing named
which carrier and model serve an operation, recorded what a routed call produced, or learned from
it. The owner asked for free routing between harnesses and models, for the evaluations to
accumulate locally, for a decision module whose material serves the user and the project, and then
for one track that also carries passing work to other sessions and gathering what they produced.

## Accepted decision blocks

### D01 — The declared (carrier, model) entry is a dispatch

`Decision-ID: ADR-0034/D01`

A **dispatch** is one declared entry: the operation it serves, the role that may take it, the
target `carrier:model@effort`, and the constraints under which it may run (write-capable or not,
the data class it may carry, the recipient class that may receive its result). Dispatches are data,
layered shipped → project → local, the stronger layer winning for the same operation and role.
The name is *dispatch*, not *binding*: a binding already means role → rung (ADR 0030/D02).

### D02 — The asked question is a decision point

`Decision-ID: ADR-0034/D02`
Superseded by veta ADR 0001/D02 (ADR-0034/D20): the module's half of this block is owned by veta; akmon keeps its own points, which its host adapter loads.

A **decision point** is a named closed question with the rule that holds when no other decider
answers, a labelled set, a gate and a policy. The word *decision* stays with ADR 0016, which owns
the record of an owner-accepted choice: the module records what was asked, what answered and how it
went — the material a decision is later taken against — never the decision itself.

### D03 — This record carries work orchestration; ADR 0030 keeps measurement

`Decision-ID: ADR-0034/D03`

Routing work to carriers, models and sessions, the records that pass between them, and the decision
module live here. ADR 0030 keeps the measurement method and its one ledger; a score row is still
the only evidence that makes a dispatch eligible for `auto`.

### D04 — The material lives on four levels: raw material local, parameters upward by scope

`Decision-ID: ADR-0034/D04`
Superseded by veta ADR 0001/D03 (ADR-0034/D20): the module's half of this block is owned by veta; akmon keeps the paths of its own stores.

| Level | Path | Holds |
|---|---|---|
| shipped | the standard tree | the shipped points and their rules |
| user | `~/.local/share/akmon/metis/episteme/` | parameters and labelled cases a user carries across projects |
| project, committed | `<dev root>/metis/` — `points.toml`, `episteme/` | the project's points and its accepted parameters versions |
| project, local | `<dev root>/.local/metis/doxa/`, `.local/metis/models/`; evaluation rows in `<dev root>/.local/` | journals, outcome rows, caches, proposals; model artifacts |

Reads go strongest first: local → project → user → shipped. **Raw material is written only
locally**; only the review cycle (D11) writes parameters upward, to the level the point's scope
names. The paths apply the module's name and its levels ([ADR 0008](0008-mythological-naming-aitna-akmon-kyklopes.md),
the metis amendment): `doxa` is local, `episteme` is the committed and the user level, and the model artifacts
stay local, named by hash in the parameters version that uses them. They are akmon's: every host of the
module keeps its own stores. ADR 0030/D04's sentence "a per-user directory is not introduced" is amended: it holds for
the measurement state, and the decision module's user-level parameters and cases are the one
exception.

### D05 — External use is a portable bundle, and an import is evidence

`Decision-ID: ADR-0034/D05`
Superseded by veta ADR 0001/D04 (ADR-0034/D20): the module's half of this block is owned by veta; nothing stays with akmon.

The material exports as one bundle: rows, journal, provenance, and the point registry they refer
to. It reads outside the project it came from. An import binds nothing and makes nothing eligible.

### D06 — The offline pilot tool travels with its JavaScript twin

`Decision-ID: ADR-0034/D06`

The offline pilot tool comes as `tools/delegate_pilot/` with its twin
([0020](0020-node-consumers-js-implementation.md)): standard library only, offline, launching no
harness. It is an **input contract** — a frozen input built from an approved commit — not a model
measurement.

### D07 — Its return half travels as well, with its open defects closed here

`Decision-ID: ADR-0034/D07`

The return half lands with its defects closed before it lands: a cited file and line are checked to
exist, a caller-supplied case id is validated before it is rendered, a mixed finding loses its label
when its justification is withheld, a recipient outside the enum is refused, and a refusal never
echoes unvalidated text from the child.

### D08 — A routed call's outcome says who labelled it

`Decision-ID: ADR-0034/D08`

The outcome of a routed call is `passed`, `failed`, `partial` or `unknown`, and its row says who
said so: the owner, a gate, the delegate's own verdict, or `unlabelled`. A graded score stays the
profile module's (ADR 0030); a delegate's own verdict is evidence and never promotes (D11).

### D09 — One launch layer serves every process that starts another carrier

`Decision-ID: ADR-0034/D09`

The provider row with its local overlay, the `carrier:model@effort` grammar, alias and `default`
resolution, the effort check and the carrier's argv (ADR 0024 D14–D17) are **one layer**, and every
process that starts another carrier uses it: the second opinion, a dispatch, a delegated stage, a
data-collection run over several models, a measurement probe. No consumer parses a target or builds
an argv of its own. A launch that may write runs only in a job worktree, under its lease, with the
actor's guards carried to it. A launch that may not write returns one bounded block the layer itself writes into
the report and the stage's checkpoint (D-TRUNK-OUTPUT (a)). *Reason:* the second copy of the grammar disagreed with the first
within a day of being written.

### D10 — A decision point has several deciders, ordered by cost, and the rule always holds

`Decision-ID: ADR-0034/D10`
Superseded by veta ADR 0001/D05 (ADR-0034/D20): the module's half of this block is owned by veta; nothing stays with akmon.

A point accepts, in the first cut, every decider kind: its **rule** (always present), **lexical
nearest neighbours** (standard library only), **embedding nearest neighbours**, a **linear model**,
a **decision model** behind a carrier, and an **LLM asked with a prompt** through D09's layer. The
champion answers every ask; the others run in shadow — local ones on every ask, remote ones by a
per-point sampling rate within a per-session budget — and a skip is journalled. A remote failure is
a deferral for that ask, never a verdict for the run.

### D11 — The module learns in a review cycle, by a policy per point

`Decision-ID: ADR-0034/D11`
Superseded by veta ADR 0001/D06 (ADR-0034/D20): the module's half of this block is owned by veta; nothing stays with akmon.

Asks, outcomes and evaluation rows **accumulate**; parameters and champions change **only in a
review cycle**, never on an ask. Only **externally labelled** outcomes promote. A point's policy is
`auto` — apply a change that beats the champion by the point's margin, and tell the developer in one
short notice what changed and why — or `propose`, the default and the only policy of a hand-written
point, which writes a proposal and reminds the developer at session start, in one line, once the
material recommends a change. Every applied change is a restorable parameters version. An
automatic change is verified before it applies by the point's stakes: the holdout gate always, and for a
high-stakes point also a second opinion from another model family, whose disagreement turns the change
into a proposal. Tuning real points is separate work.

Superseded in part by [D19](#d19--a-change-is-judged-by-a-test-on-the-holdout-not-by-a-margin) (the margin).

### D12 — Live-session messaging is a measured carrier; a hand-over is a checkpoint and a report

`Decision-ID: ADR-0034/D12` · extended by [D22](#d22--delivery-is-a-ladder-of-channels-apart-from-control), which owns the channels and their order.

Passing work to another live session is part of this track and is tried on every harness the track
launches. A harness's session-messaging carrier is used only after a probe on its version is
recorded; elsewhere the work goes as a printed prompt and the gap is stated. Whatever the carrier,
the hand-over is the same pair of records: the **checkpoint** the receiving session starts from, and
the **report** it returns as a file — so moving work to another session, harness or model never
depends on the answer staying in anyone's context. In the controlling style a message to a live
session is sent only on the developer's confirmation.

### D13 — The decision module is a separable module with its own contract

`Decision-ID: ADR-0034/D13`
Superseded by veta ADR 0001/D01 (ADR-0034/D20): the module's half of this block is owned by veta; akmon keeps the host adapter.

The decision module is built as a module of its own at the repository's root, so it can leave akmon
for its own repository and serve other hosts. It speaks a **standard, versioned request and response**
(an ask, an answer, an outcome, an error — JSON with a schema), is **configured by one file** the host
passes — the folders where its raw material, its parameters by scope and its model artifacts are kept —
and **knows its own models**: a registry of models of every kind (rules, nearest-neighbour indices,
linear, probabilistic, mathematical, neural, general LLMs through a harness, decision models behind an
API, external models local or remote), each reached through one of a closed set of adapters. A
**verifier** — a gate, a test run, a backtest — is how a host labels outcomes. The module imports nothing
from its host; akmon is its first host, through a thin adapter. **Its documents live in its own folder**
— its design, specification and decision log move there when the folder appears, an exception to
[ADR 0023](0023-project-documents-layout.md)'s layout, so they leave with it. **It has two implementations, Python and node,**
held to one contract and one conformance corpus and sharing one material, so it answers and learns in a
project that runs akmon without Python ([ADR 0020](0020-node-consumers-js-implementation.md) D01, D02); where
neither is installed, every point answers by its rule (D10). Its name is `metis`, and its material's levels
are `doxa` and `episteme` ([ADR 0008](0008-mythological-naming-aitna-akmon-kyklopes.md), amendment "the
reservoir gains metis").

### D14 — A session keeps one checkpoint, in the work layer

`Decision-ID: ADR-0034/D14`

Direction is kept per **session**, not only per unit. A session's checkpoint lives in the work layer
`.ergon/` — beside its unit when it holds one, in a sessions folder of its own when it holds none — and
moves with the session when the session takes another unit, leaving a chain of files. It is rewritten,
not appended; what git knows is read, not written; one session writes it. Four records carry work and
are named once: the **checkpoint** (a session), the **brief** and the **report** (a stage), the **park
note** (a unit); older hand-over files are not migrated. Where a harness fires an event before compaction,
it carries the reminder to write the checkpoint, used only after a probe on that harness.

*Amended (D-BRIEF-SHAPE (a), D-BRIEF-TRACKER (a)).* The **brief is one task contract**: a goal with its measure;
its sources, each with its status and its pin to a commit; its scope and what is out of it; the working shape —
each assumption with the check that tests it; what is decided, by code; what is open, each with who answers and
what the stage does until then; the steps; and *done when* as the scenario ids and each gate as a command with its
expected result. A session that never saw the conversation can act on it alone. An athlos is **ready** when its
specification is accepted, its steps are its scenario ids, the athloses before it are done and its paths are
declared, and `park hold` refuses one that is not. A task in an external tracker carries the same contract made
portable — goal, sources, scope, out of scope, working shape, open with defaults, done when; no local reference,
every source reachable and pinned — and that form's check waits for a measurement on real tasks.

### D15 — One read-only tool shows the plan and gathers an ergon

`Decision-ID: ADR-0034/D15`

The backlog's graph and an ergon's roll-up — its athloses, branches, worktrees, sessions, checkpoints and
changed paths — are one read-only tool that calls no model and reads only records and git. Each ergon names
its **working branch** in its plan's header, by default the branch the owner is on; the tool prints the
carry into it and confirms it by content, and the owner carries.

### D16 — The development-efficiency concept is adopted in full

`Decision-ID: ADR-0034/D16`

Every package of the development-efficiency concept is adopted, including narrowing the default of
delegation to what the concept proposes and denying `git stash` in favour of a proof that a test fails
without the change. The packages land as their own work (B7), each changing the rule it touches — the entry
file's delegation clause, the guardrail, the test rules — where that rule is owned; its numbers are measured
again on akmon's own sessions before any of them is relied on.

### D17 — The specification's cycle is a pipeline, its mechanics a tool, its entry a skill; its scale is set by risk

`Decision-ID: ADR-0034/D17`

The specification's lifecycle — explore, specify, review, implement, verify, land, merge — is owned by one
pipeline, `pipelines/spec-flow.md`, with the scale table that says which stages a change takes. The design,
code and review pipelines and the architect, engineer and review roles name the stages they serve and link
to it, restating none. What a program can do — the check, an athlos's derived state, landing — is a shipped
tool with its JavaScript twin, `akmon tool spec check|show|land`. A thin skill, `spec`, is the one entry a
person or an agent calls, with a verb per stage, and owns no rule: a rule a skill alone carries never reaches
a role that does not trigger it. OpenSpec itself is not installed ([0023/D08](0023-project-documents-layout.md)).
The **scale** is set by risk, not by the size of a diff: an unchecked assumption that would change the design
sends a change to stage 0 first; several athloses, a new public contract, a rule for other work or more than
one owner decision make it large (a design, a specification, a decision block); new behaviour inside one block
with at most one decision is medium (a delta in that block's specification); a fix is small (a task row and a
test that fails before it). A change that outgrows its scale mid-work stops and is scaled again. The design is
[spec-notation](../design/work-orchestration/spec-notation.md) §3, §3.1 and §8.

### D18 — peira: a hypothesis is tried, with its bar fixed first, before a design depends on it

`Decision-ID: ADR-0034/D18`

Stage 0 of the cycle is **peira** ([0008](0008-mythological-naming-aitna-akmon-kyklopes.md), amendment "the
reservoir gains peira"): a hypothesis — one claim, a bar written before the first measurement, a probe, a
verdict — tried before a design rests on it. A "no" is kept, as the experiments index keeps it. It takes
**three forms by scale**: a line in a task row or an athlos's notes, a file `<DEV>/peira/<id>-<slug>.md`, or a
folder `<DEV>/peira/<id>-<slug>/` whose code lives only in `prototype/` and never graduates. A hypothesis is
**portable** — it cites no plan, checkpoint or work file — and graduates by a copy that never overwrites or
commits: into the same project when akmon is attached to it, or into a new project's repository when it began
in the developer's lemnos ([0035](0035-lemnos-the-general-repository.md)). Its **raw materials stay in its
ergon's `materials/`**, under the dotted folder git never holds ([0023/D07](0023-project-documents-layout.md),
[0028/D01](0028-park-and-resume-the-kit-and-the-dotted-layer.md)); what the probe showed is written into the
committed `measurements/`. A parked hypothesis waits for an **event**, never a date. The design is
[peira](../design/work-orchestration/peira.md).

### D19 — A change is judged by a test on the holdout, not by a margin

`Decision-ID: ADR-0034/D19` · supersedes [D11](#d11--the-module-learns-in-a-review-cycle-by-a-policy-per-point)
only in "beats the champion by the point's margin".
Superseded by veta ADR 0001/D07 (ADR-0034/D20): the module's half of this block is owned by veta; nothing stays with akmon.

A change applies, or is proposed, only when a test on the paired answers of the champion and the change, over the
same temporal holdout cases (one per artifact and point), finds it better. A new parameters version of the
champion — a rebuilt index, refitted weights — is a challenger like any other and takes the same test; an applied
version stands until the next review. A closed point uses the exact McNemar test, p < 0.05, with Holm's correction
over the challengers of one review ([Dietterich, 1998](https://doi.org/10.1162/089976698300017197)). A numeric
point uses a paired bootstrap of the error difference: the 95% interval lies below zero, and the seed is reported.
Versions that never disagree propose nothing. For a decider that gives a probability, a paired bootstrap of the
Brier difference guards an automatic change: an interval wholly above zero turns it into a proposal. A threshold
change of the same decider is always proposed, never applied, with precision and recall and their intervals; the
proposal names the option of a declared measure applied by `auto`. Cost and availability are still scored beside
the test. The design is [decision-module](../design/work-orchestration/decision-module.md) §7.2.

Rejected: a margin and a minimum count; a margin on top of the test; keeping a refit on its holdout score alone;
the Wilcoxon signed-rank test; the Brier test as a second condition to win; DeLong's test of AUROC; thresholds
applied automatically before A84.

### D20 — The decision module is veta, a project in its own repository

`Decision-ID: ADR-0034/D20`

Supersedes D13 in its name and its home, and D04 in its level names and paths. The decision module is **veta**,
a project in its own repository (https://github.com/akumidv/veta) from its first line; it is not built inside
akmon first. Its design, specification, record formats and decision log live there. The module's blocks of this
ADR — D13's contract, D02, D04's levels, D05, D10, D11 and D19 — are restated in veta's ADR 0001, which owns them
from then on; each gains "Superseded by veta ADR 0001/Dnn". akmon keeps only how it hosts veta: its host adapter,
its own points, where it writes and reads records at its artifacts, and the paths of its stores — one host design
in this track.

akmon depends on veta in both implementations, symmetrically: the Python distribution on veta's Python package,
the npm package on veta's node package. ADR 0009 §1 is amended: akmon's only runtime dependency is veta, itself
standard-library only, and verify asserts that set. Until veta is published, the manifests take it from its
repository by a git reference; the distribution name and the switch to a version range from a package index are
decided at veta's first publication. In a mounted mode, where no package is installed, every point answers by its
rule (D10). The dependency lands with the host adapter, once veta builds.

veta's name is not taken from akmon's reservoir: ADR 0008's amendment "the reservoir gains metis" is withdrawn,
`metis` returns to the reservoir, and veta's own names are English.

Rejected:
- **Built inside akmon, leaving later by `git subtree split`** (D13 as written): nothing is built yet, so leaving
  now costs a copy of three documents, and two repositories from the start keep the one-way dependency honest.
- **veta as an optional extra of akmon:** a consumer's points would answer by rules alone without saying so, and
  the two implementations would differ in what they install.
- **A path to a local checkout in the tracked manifest:** every other clone and CI lack the path.

### D21 — Automatic selection only narrows, and a substitution is disclosed

`Decision-ID: ADR-0034/D21`

Automatic selection of a dispatch only narrows what the binding and the style already permit. A stale or missing
fact is a typed no-route, never a guess. A launch on a carrier other than the session's own prints one line naming
the carrier, the model and the reason. The switch is off by default.

The reason: a measurement becomes a choice, never a permission, and the owner always sees which model did the work.
These are rules, not parameters. The design is
[launch-and-routing](../design/work-orchestration/launch-and-routing.md).

### D22 — Delivery is a ladder of channels, apart from control

`Decision-ID: ADR-0034/D22` · extends [D12](#d12--live-session-messaging-is-a-measured-carrier-a-hand-over-is-a-checkpoint-and-a-report)

Handing work to another live session is two modules. **Control** owns the assignment: whether the style permits
the send, which enrolled peer takes it, its state, its acceptance. **Delivery** owns the channels: it carries one
line that names the brief to one peer and says whether it was sent, deferred or unavailable. Control knows no
endpoint, and delivery judges no work.

The channels form a ladder, the most automated first: the harness's own session messaging; a terminal wrapper that
can address the session; a file inbox the session reads; the prompt the developer pastes by hand. Delivery starts at
the highest rung the peer has and goes one rung down when a channel is unavailable or no acknowledgement comes
within its bound. The manual send is the floor and is always there. A channel is a rung only after its probe
(D12).

The contract is the same on every rung and lives in files: a brief, an acknowledgement that opens the report, a
closing line with the assignment's id. A signal from a channel only wakes the head; the files decide. A send with
no acknowledgement is *unknown*, not failed, so a repeated send carries the same assignment, and a peer that has
started refuses it: two sessions never do one assignment.

Delivery interrupts nobody and answers no dialog: a peer whose state is unknown is left until it is idle. The
developer enrols a peer once, and that covers later sends to it; the style's confirmation (D12) stays. A message
or the role of a head gives the receiver no right it did not have.

Rejected: one fixed channel, since no channel reaches every harness; completion read from a terminal's status,
which can say "done" before the answer exists (M266); a raw terminal address given by the caller, which skips the
check of who receives the work. Reopened by a channel that confirms delivery and completion itself on every harness.

### D23 — A dependent session keeps its context, runs its own subagents, and stays the developer's to steer

`Decision-ID: ADR-0034/D23` · extends [D22](#d22--delivery-is-a-ladder-of-channels-apart-from-control)

A **dependent session** is an enrolled peer that takes a series of related assignments from one head. It is
chosen over a subagent when the next task gains from what the last one taught, when the work needs another
provider, or when the developer wants to watch the work and step in; a single short step stays a subagent's.

- **Its own subagents.** It may start subagents of its own harness, on models chosen by the kind of work, inside
  the scope and the worktree of its brief and under the work style's rule. They start no further subagents. It
  answers for their work, and its report names what it gave to whom. Another session or another provider is called
  by the head only.
- **Its memory.** Every brief is whole without the conversation; the kept context only saves reading. What must
  outlive a cleared conversation is in the session's **card**, a short file the head keeps and the session reads
  before each assignment.
- **Care of its context.** Only between assignments, after acceptance: the same work with room left goes on, the
  same work past the threshold is compacted, other work starts from a cleared conversation. The head compacts by
  itself. It clears only with the developer's consent, given each time, since a cleared conversation is gone.
- **The developer's word.** What the developer says in that session outranks the brief. The session writes it into
  its report on a line of its own, so the head does not read it as a departure from the brief. When the developer
  may have written there since the last acceptance, the head asks before it compacts too.

Acceptance stays with the head (D22): a report and green tests do not close an assignment.

Rejected: repeating the standing remarks in every brief, since a remark is easily left out; the head clearing by
itself, since it cannot always see that the developer wrote there; the head only proposing a compaction, a manual
step after every task for an act that keeps the substance. Reopened by a harness that restores a cleared
conversation, or by a record that shows who typed each turn.

## Consequences

- Every new consumer of another carrier is a caller of one layer; the second opinion becomes one
  routed operation.
- A routed call, an ask and a hand-over each leave a row or a file the next session can read; the
  orchestrator's view of what happened is built from them, not from its context.
- Nothing changes for a project that does not turn routing on: the mode is `off` by default.
