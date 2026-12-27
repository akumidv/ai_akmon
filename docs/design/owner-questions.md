# Questions to the owner — decide what the record settles, ask only what is the owner's

> **Stage: accepted.** Task: A97. Decisions: [ADR 0038](../adr/0038-questions-to-the-owner.md) (accepted).
> Specification: [owner-questions](../specs/owner-questions.spec.md). Evidence:
> [a97-question-load](../../meta/experiments/a97-question-load.md). It is separate from the staged task run (A96,
> [staged-task-run](staged-task-run.md)); the two are built in parallel.

## 1. The problem

The owner's words, restated: in every way of working — an attended session, delegation, a session led by the
developer, an autonomous run — the agent asks many questions where every option but one is plainly unfit, or where
the decision is in fact already taken. Either the alternatives were worked out badly, or the answer was already
there, and then the question should not be asked. A summary of the decisions taken, each with its grounds, serves the
owner better than a card per question.

The same holds for specifications: each one is worked out from scratch, question by question. That turns the
developer into a gate on every step, while the developer's job is to shape specifications and then accept the
implementation built against them. Most specification work needs few questions: many tasks are typical, and how the
industry does them can be found in sources and best practice, recorded in the decision with the rejected alternatives
and the reasons, as a recommendation is today.

Today's rules push the other way. The collaboration rules make every request a coded item with options and a
recommendation, and the common guardrail makes every consequential choice in math, data shape or architecture the
owner's before it is built. Nothing says which choices are *not* consequential, so an agent that wants to be safe
asks everything — and the owner's answer, most of the time, is the recommendation (the evidence, §2).

## 2. The evidence

[a97-question-load](../../meta/experiments/a97-question-load.md) measures the request rounds of akmon and the owner's
other projects, across Claude Code, Qwen Code and Codex sessions. Two raters labelled
the items — a Qwen model, and an Opus model of the same family as the agent that asked most of them — and two
further readers drew conclusions from the measurement without seeing each other's, the second reviewed by Codex. What
holds across them:

- **The avoidable share is large but not pinned down.** The raters put it at 22% and 71%; on the items both labelled,
  they agree on "not needed" for 29% — agreement, not a floor (κ = 0.19). Both saw the owner's answer while labelling,
  so every share is an upper reading until a blind re-rating (§7).
- **Settled and single-viable items** — an accepted record or an earlier answer decides them, or the agent's own
  weak-spot line disqualifies every other option — are the clearest class to decide and list.
- **Taste is its own class.** Names, public formats, scope and priority were overturned in 14 of 28 answered items, 9
  by choosing another option — and they are mostly low risk, so a risk grid would send them to the agent.
- **Framing misses** — the question asked about the wrong thing — are most of the overturns among the items an agent
  would decide alone (20 of 25), though not in the taste or high-risk groups.
- **The owner repeats the same additions:** cite sources and rejected options; explain plainly with an example; do the
  design pass before asking; ask the rule for the class, not the instance; "record it" after accepting.
- **A text put for acceptance was not shown.** Three requests in one later session named a block by its code and the
  owner had to ask for it ("I see no block"). *Requirement:* a request to accept a text carries the whole text.
- **A linked design was split into questions.** The owner asked for a design decision with its variants instead of a
  list of codes. *Requirement:* interdependent choices are put as one design with compared variants. Both stand as
  rules in [collaboration](../../rules/collaboration.md) § Writing a request until this design is settled.
- **Carrying an item forward unchanged** is load of its own: 41 items were listed again with nothing new.

## 3. The concept — three gates before a question reaches the owner

Every point the agent would put to the owner passes three gates in order; it reaches the owner only if a gate sends it
there.

**Gate 0 — is it already settled?** The agent looks, in this order, and stops at the first that answers:

1. the owner's earlier answers — this session's ledger (§4), the checkpoint, the task's decision comments (task-model
   §3.6), memory notes;
2. the accepted records — an ADR block, an accepted specification, a design's "decided" rows, a rule or profile;
3. a fact a check settles — the code, a test, a registry, a probe;
4. how the industry does it — documentation, standards, well-known practice, found by
   [knowledge-lookup](../../pipelines/knowledge-lookup.md) and **read at the source, outside the session**. What the
   model remembers is only a lead for the search, never the source. A point that rests on a model, math, a development
   pattern or an architectural choice is checked against several sources, and deliberately against the competing ones:
   rival concepts, the standards that apply, and how the leading players in the field solved it. The line records each
   source read, with its link, and what the competing ones say;
5. a default the project or the tool documents — taken, and written down as a decision, so a default is never
   applied silently. A default the agent itself proposes is not a source, and a gate-1 point is never settled by a
   default.

**The framing check comes first.** Before any source is consulted, the agent states the premise of the point in one
sentence and checks it against what the owner already said about the task's scope and against the records; where the
point is one instance of a rule, it is put as the rule for the class. A point whose premise fails is reframed before
it goes on.

What a gate-0 source settles is **decided and listed with its source**, never asked. An answer the owner has given the
same way several times is a missing policy: it goes to the learning cycle as a rule candidate, not into another card.

**Gate 1 — is it the owner's by authority?** Always the owner, however simple:

- irreversible, or costly to undo: a published name, a data format already written by others, a history rewrite;
- outward-facing: a publication, a push, a message to a person, a payment;
- privacy, security, credentials;
- a change to an accepted decision block;
- a point of a class asked one by one — architecture and security to start, extended by a project (ADR 0038/D12);
- every action (the `G-` items) — the collaboration rules' "each action needs its own code" stands.

An autonomous run that meets a gate-1 point stops with the task marked for supervision; it never decides it.

**Gate 2 — taste, then risk.** What remains is sorted:

- **Taste** — a name, a public format, the scope of the work, a priority: the owner's, however low the risk, offered
  with a proposed default; while it is open, only the work that rests on it waits (ADR 0038/D05).
- **High risk** — costly to get wrong and not caught cheaply later: the owner, with the alternatives laid out and the
  lookup done.
- **The rest** — the agent decides after laying out the alternatives and the sources, and lists it. A high-stakes
  practice decision also takes an independent check (§5). Whether the difficulty of a point should add a check of its
  own is not yet measured.

A third test cuts across both: **confidence**. A point the agent would decide but cannot decide with high confidence,
or whose reversal would be costly, goes to the owner. Confidence only narrows what the agent decides; it never
widens it — no confidence, however high, moves a gate-1 point to the agent.

**What reaches the owner is asked well.** Before a question is put, its context is described: **where the problem
shows** — the file, the command, the step of the work, the case where it bites — and **what it is about**, in one or two
sentences the owner can check without the conversation. A question that rests on a model, math, a pattern or an
architectural choice carries the sources read outside the session, the competing concepts and standards among them
(gate 0, item 4). Then: in plain words with one example per option, after the design pass, one
item per decision; an item carried from an earlier reply is listed once more only when something material changed,
otherwise it stays in one pending list.

**The same gates bind a delegate.** A question a delegate or a worker raises passes gates 0–2 in the head session
before it joins the owner's block, so a delegate's uncertainty does not reach the owner raw.

Risk is read from reversibility and blast radius: how much other work rests on the choice, and how the error would
show — caught cheaply by a test or a review, or found late in use.

## 4. The decision ledger — what replaces the cards

Each point decided at gates 0 and 2 is one line in a **decision ledger** the agent keeps and shows in the reply in
place of a card:

```
- D-<code> — <the choice> — <why, one sentence> — source: <the record or the external link> — rejected: <option>: <why>
  — confidence: high|medium — reversible: <how to undo>
```

- The reply carries the ledger under **Decided** above the `Needed from you` block, which keeps only the gate-1 and the
  high-risk gate-2 items. Each item that does reach the owner says which gate sent it there, the evidence, and what
  the agent already tried or looked up. The owner reads the ledger in one pass and vetoes a line by its code; silence keeps it —
  unlike a card, a ledger line needs no answer, because what it decides is reversible by construction. A vetoed line
  is not dropped: it re-enters the gates with the veto as new evidence, and the decision taken in its place is a new
  line.
- A specification carries its ledger as its decisions section: each requirement's choice with its source and its
  rejected alternatives, so the owner who accepts the specification accepts its ledger with it, in one act.
- The ledger is a record: it lives where the work's decisions live (the checkpoint, the task's decision comments, the
  design's decided rows) and is the input gate 0 reads next time.

## 5. Minimising wrong decisions

- **Sources over judgement.** A gate-0 line names its source; a line that rests on a model, math, a pattern or an
  architectural choice names the external sources actually read, the competing ones included — never a source recalled
  from memory alone; an industry-practice line names at least one external
  source, linked.
- **Alternatives laid out before the decision.** The ledger's `rejected` field is required; a line with no real
  alternative is a gate-0 fact, not a decision.
- **An independent check for the high-stakes ones.** A high-stakes practice decision is checked blind — by a delegate that sees the
  question and the sources but not the producer's conclusion — its reader chosen as ADR 0024 chooses a second opinion;
  where it can only be of the producer's own family, the reply says the check was weaker. When several checks disagree, one reconciler with a clean context gives the verdict.
- **A decider measured before it decides.** Where a model, rather than the agent's own judgement, scores a class of
  points (the decision module's points), it runs in shadow first — its answer recorded beside the owner's — and binds
  only after its record on the owner's own past answers passes a bar. The owner's answers are the labelled cases it
  learns from.
- **Measured, then tuned.** Every veto of a ledger line is a miss; the rate per class and per project says where the
  gates are too loose. The decision module (veta) learns it from the start, through the point `question.route` (§6); the concept does
  not wait for it.

## 6. One rule, one skill — consolidating what exists

How a point is put to the owner is already ruled in several places, each owning a piece; the gates above would add a
fifth. They are merged into **one decision** — one ADR block that owns *how a point is routed and asked* — and **one
skill** that carries it, while the other carriers keep a one-line pointer.

| Today's owner | What it says now | What it becomes |
|---|---|---|
| `rules/collaboration.md` § Writing a request | write for the owner; spell out a term on first use; one concrete example per option; a request called unclear is asked again with an example; another agent's proposal is an option; a question needing the owner's own knowledge may stay open | merged: the context (where the problem shows, what it is about) comes first; the rest kept |
| `rules/collaboration.md` § Codes, § The closing block, § The owner's answers | a code per request; `Needed from you` with `Decide` and `Act`; each item decides alone; no default; "all as recommended" accepts decisions only | kept as the *form* of what reaches the owner; the block narrowed to gate-1, taste and high-risk items; the ledger (§4) added above it; an unvetoed settled or practice line stands, and writing an accepted decision into its record follows from the acceptance (ADR 0038/D07, D04) |
| `rules/templates.md` § Owner request item | the item shape: Σ, options with cost and weak spot, recommendation | gains the context line first and the sources read; the ledger line's shape is added beside it |
| `guardrails/_common.md` § Verify against reality | consequential choices in math, data shape or architecture are the owner's; a math question first gathers how the industry does it | the floor stays a pointer to the one decision; math and data shape are accepted by package, architecture and security one by one (ADR 0038/D12) |
| `pipelines/knowledge-lookup.md` | where knowledge comes from: the project's records, then the documentation, then the web; record what was found | gains: memory is a search lead only; for a model, math, pattern or architecture point, several external sources, the competing concepts, standards and leading players among them |
| `rules/unattended.md` | a delegate reports a consequential choice instead of making it | points to the one decision: settled and lower-risk practice points decided and listed, taste, high risk and gate 1 reported; an autonomous run goes on only with work that does not rest on them (ADR 0038/D09) |
| (none) | the gates, the framing check, taste, the ledger | the new part of the one decision |

**The skill** carries the procedure an agent runs before it writes any question: the framing check, gate 0's
sources in order (the external lookup included), gates 1 and 2, then either a ledger line or a request item in the
template's shape. It loads where a question is about to be written — any role, any style — so the rules' text stays
short and the procedure lives in one place.

**Backed by a veta point.** The routing itself is a decision point of the module: `question.route`, from the start (ADR 0038/D13),
whose answer is *decide and list* / *ask* / *taste: propose and ask*, with the class and the settling source as its
explanation. It answers by its rule first — the gates written as a rule, which always holds (ADR 0001/D05 in veta) —
and learns from the owner's answers: a veto of a ledger line or an overturned recommendation is the label, recorded at
its artifact (the task, the review) as every veta case is. A learned decider replaces the rule's answer only after the
holdout test (veta ADR 0001/D07) and a promotion the owner approves, never for a gate-1 point or a class asked one by
one; elsewhere it may move the answer either way, and a promotion toward deciding shows its evidence by class (ADR
0038/D13). Until veta's review cycle is built — at veta's commit 797e1eb it is specified, not built — the rule answers
and only labels are collected.

| Carrier | Change |
|---|---|
| the one ADR block | owns the gates, the framing check, taste, the ledger, the context and the source rule |
| the skill `decide` | the procedure above, with its references: the template, the ledger line, the source checklist |
| a veta point `question.route` with its rule | the routing as a decision; labels from vetoes and overturns |
| `rules/collaboration.md`, `rules/templates.md`, `guardrails/_common.md`, `rules/unattended.md`, `pipelines/knowledge-lookup.md`, `pipelines/design-flow.md`, `pipelines/spec-flow.md` | each keeps its form and a pointer; the merged text leaves them |
| the learning skill | a repeated answer becomes a rule candidate |
| a check | the ledger line's fields and the request item's context line, as the collaboration checks count headings today |

## 7. Answered — the owner's calls

The owner answered the seven calls, then the two the routing raised; ADR 0038 carries each in its block:

- **Silence and the ledger** — a settled or practice line the owner does not veto stands; taste and high-risk points
  are never lines (D07).
- **Taste and provisional progress** — only the work that rests on an open taste point waits (D05).
- **"Record it"** — writing an accepted decision into the record the item named follows from the acceptance; every
  other action keeps its code (D04).
- **Acceptance as a package** — math and data shape by package; architecture and security, and the classes a project
  adds, one by one (D12).
- **What a delegate and an autonomous run may decide** — settled and lower-risk practice points, listed; the rest
  reported (D09).
- **The skill's name** — `decide` (D01).
- **veta from the start** — the routing is the veta point `question.route` from its first athlos, so a change in veta
  shows in akmon at once (D13).
- **The host adapter** — the smallest, for `question.route` alone; the record store over the trackers, harvest, the
  launcher, the session-start line, the store paths beyond `local` and the other points stay with the host design
  (D13).
- **What a learned answer may do** — outside gate 1 and the classes asked one by one, a promoted learned answer may
  move the rule's answer both ways; each promotion is the owner's, and one toward deciding shows its evidence by
  class, since taste was overturned in half the measured cases (D13).

Before the rules bind (ADR 0038/D11, decided and listed, vetoable) — the measurement that settles the largest doubt:
a blind re-rating of a stratified sample (about 150 items, rare authority cases included) from the text and records
available before the answer, by two model families under a written rubric, with the owner adjudicating a subset;
then a prospective shadow ledger that counts vetoes, late catches and rework per class.
