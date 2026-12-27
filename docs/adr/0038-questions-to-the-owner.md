# 0038 — Questions to the owner: decide and list what is settled, ask only what is the owner's

- **Status:** Accepted for **D01–D13** (D-A97-ADR-TEXT (a)), after the owner read the whole text; the gates bind only
  after the shadow cycle (D11). The owner answered the seven calls of task A97 and the blocks carry the answers:
  D-A97-SILENCE (a), D-A97-TASTE (a), D-A97-RECORD (a), D-A97-DELEGATE (a), D-A97-SKILL-NAME (a) `decide`,
  D-A97-PACKAGE (a) with the classes asked one by one, D-A97-VETA (b) the routing a point of veta from the start; then
  D-A97-VETA-HOST (a) the smallest host adapter, for `question.route` alone, and D-A97-LEARNED-SCOPE (a) a promoted
  learned answer may move the rule's answer both ways outside gate 1 and the classes asked one by one.
- **Owner:** akuminov@gmail.com
- **Amends (once the gates bind, D11):** [rules/collaboration.md](../../rules/collaboration.md) § The owner's answers ("No
  default", "each action is closed only by an answer with its own code");
  [guardrails/_common.md](../../guardrails/_common.md) § Verify against reality (math and data shape accepted by
  package, architecture and security one by one) and § Analysis before mutation (an accepted decision's recording);
  [rules/unattended.md](../../rules/unattended.md) § The go-ahead and the owner's choices, § The report and § An
  autonomous run; [rules/templates.md](../../rules/templates.md);
  [pipelines/knowledge-lookup.md](../../pipelines/knowledge-lookup.md);
  [pipelines/design-flow.md](../../pipelines/design-flow.md) and [pipelines/spec-flow.md](../../pipelines/spec-flow.md)
  (a pointer in place of the merged text).
- **Relates:** [0031](0031-work-styles-delegating-and-controlling.md) (the styles and actors the gates read) ·
  [0034/D20](0034-work-orchestration.md) (akmon depends on veta; where no package is installed, the rule answers) ·
  [0024](0024-second-opinion-by-model-priors.md) (the second reader of a blind check) · A96, the staged task run
  ([design](../design/staged-task-run.md)), whose "question mid-stage" exit applies these gates inside a stage.
- **Specification:** [owner-questions](../specs/owner-questions.spec.md).

## Context

In every way of working — a session the owner attends, delegation, a session the developer leads, an autonomous run —
the agent puts to the owner questions whose alternatives but one are plainly unfit, or whose answer an earlier answer
or an accepted record already gives. Specifications are worked out question by question, so the developer gates
every step instead of shaping the specification and accepting its implementation.

The measurement [a97-question-load](../../meta/experiments/a97-question-load.md) labelled the request rounds of akmon
and the owner's other projects:

- the avoidable share is large but not pinned down: the two raters put "not needed" at 22% and 71%, agree on 29% of
  the items both labelled (κ = 0.19), and both saw the owner's answer;
- settled items — an accepted record, an earlier answer or a check decides them, or the agent's own weak-spot line
  rules out every other option — were overturned in 19 of 157 answered cases (12%), 15 of them framing misses;
- practice items decided with sources would have been overturned in 6 of 64 (9%);
- taste — names, public formats, scope — was overturned in 14 of 28 (50%), 9 by choosing another option,
  though mostly low risk;
- framing misses — a question asked about the wrong thing — were 20 of the 25 overturns among the items an agent
  would decide alone, and none of the 5 wrong options there was irreversible;
- the owner repeats the same additions: cite sources and rejected options; explain with an example; do the design pass
  first; ask the rule for the class; and "record it" right after accepting, 15–17 times on its own.

Today's rules push the other way: every request is a coded item with options; an unanswered request stays pending;
each action needs its own code; and every consequential choice in math, data shape or architecture is the owner's,
with nothing saying which choices are *not* consequential.

How others split decisions, read at the source:

- **Reversibility as the split.** Amazon's 2015 shareholder letter separates "consequential and irreversible or nearly
  irreversible – one-way doors", made "methodically, carefully, slowly", from reversible "two-way doors" that "can and
  should be made quickly by high judgment individuals or small groups", and warns that large organisations apply the
  heavy process to both
  ([2015 letter](https://www.sec.gov/Archives/edgar/data/1018724/000119312516530910/d168744dex991.htm));
  the 2016 letter adds that most decisions "should probably be made with somewhere around 70% of the information you
  wish you had" ([2016 letter](https://www.aboutamazon.com/news/company-news/2016-letter-to-shareholders)).
- **Silence as consent, votes for the few.** The Apache Software Foundation's lazy consensus: "you don't need to get
  explicit approval to proceed", "Silence indicates consent", while votes are kept for "the few things that need
  official approval for legal or process reasons", such as a release or a new committer
  ([decision making](https://community.apache.org/committers/decisionMaking.html),
  [glossary](https://www.apache.org/foundation/glossary.html)).
- **The competing model: one named decider per decision.** Bain's RAPID gives every decision one "decide" role that
  "makes the final decision and commits the organization to action", with "recommend" gathering input and drafting
  the recommendation ([RAPID](https://www.bain.com/insights/rapid-decision-making/)). Read literally it keeps every
  decision with the owner; read with the gates, the owner is the decider of gate-1 and taste points and the agent the
  recommender of all the rest, whose recommendation stands unless the owner decides otherwise.
- **The record of a decision.** Nygard's ADR keeps the context, the decision, a status that starts "proposed" and the
  consequences, and keeps reversed decisions rather than deleting them
  ([Nygard](https://www.cognitect.com/blog/2011/11/15/documenting-architecture-decisions)); MADR adds "Considered
  Options" and "Pros and Cons of the Options"
  ([MADR template](https://raw.githubusercontent.com/adr/madr/main/template/adr-template.md)).
  The ledger line (D07) is that record cut to one line, with the rejected options required.

## Decision blocks

### D01 — One decision owns how a point is routed and asked; the skill `decide` carries it, a veta point answers it

`Decision-ID: ADR-0038/D01`

How a point the agent would put to the owner is routed — decided and listed, or asked — and how it is asked, is owned
by this ADR alone. Three carriers apply it:

- **The skill `decide`** carries the procedure an agent runs before it writes any question: the framing check (D02),
  gate 0 (D03), gate 1 (D04), gate 2 (D05), then a ledger line (D07) or a request item (D08). It loads wherever a
  question is about to be written, in any role and style.
- **The veta point `question.route`**, from the start (D13): the skill states the point's class and source, veta
  answers by the point's rule, journals the ask, and learns from the owner's vetoes and overturned recommendations.
  A learned answer never replaces the rule for a gate-1 point or a class asked one by one (D12); elsewhere a learned
  answer the owner promoted may move the rule's answer either way (D13).
- **The other carriers keep a pointer.** `rules/collaboration.md`, `rules/templates.md`, `guardrails/_common.md`,
  `rules/unattended.md`, `pipelines/knowledge-lookup.md`, `pipelines/design-flow.md` and `pipelines/spec-flow.md`
  keep their form — the codes, the `Needed from you` block, the item shape — and a one-line pointer here; the merged
  text leaves them.

### D02 — The framing check comes before any gate

`Decision-ID: ADR-0038/D02`

Before any source is consulted, the agent states the premise of the point in one sentence and checks it against what
the owner already said about the task's scope and against the records. Where the point is one instance of a rule, it
is put as the rule for the class. A point whose premise fails is reframed before it goes on.

### D03 — Gate 0: what is already settled is decided and listed with its source

`Decision-ID: ADR-0038/D03`

The agent looks, in this order, and stops at the first that answers:

1. the owner's earlier answers — the session's ledger, the checkpoint, the task's decision comments, memory notes;
2. the accepted records — an ADR block, an accepted specification, a design's decided rows, a rule or a profile;
3. a fact a check settles — the code, a test, a registry, a probe;
4. how the industry does it, read at the source (D06);
5. a default the project or the tool documents.

What a source settles is decided and listed with that source, never asked. A default the agent itself proposes is not
a source. Gate 0 never settles a gate-1 point: an action, or a point D04 names, goes on to gate 1 whatever source
answers it, and the source becomes its item's recommendation. An answer the owner has given the same way several
times is a missing rule: it goes to the learning cycle as a rule candidate.

### D04 — Gate 1: what is the owner's by authority is always asked

`Decision-ID: ADR-0038/D04`

However simple, these go to the owner:

- the irreversible or costly to undo — a published name, a data format others already write, a history rewrite;
- the outward-facing — a publication, a push, a merge into the default branch, a message to a person, a payment;
- privacy, security and credentials;
- a change to an accepted decision block, a guardrail or a rule;
- a point of a class asked one by one (D12);
- every action, as a `G-` item — except writing an accepted decision into the record the item named, which follows from
  the acceptance: the owner wrote "record it" 15–17 times right after accepting, an extra round each time. Commits,
  pushes and every other action keep their own code.

An autonomous run that meets a gate-1 point never decides it: it records the point where the owner reads it and stops
the work that rests on it.

### D05 — Gate 2: taste goes to the owner, then risk decides

`Decision-ID: ADR-0038/D05`

What passes gates 0 and 1 is sorted:

- **taste** — a name, a public format, the scope of the work, a priority — goes to the owner however low its risk,
  with a proposed default; while it is open, only the work that rests on it waits and the rest goes on, as A96's
  "question mid-stage" does — the alternatives were to proceed on the default, overturned half the time, or to stop
  the whole task, which costs the owner the wait and a relaunch;
- **high risk** — costly to get wrong and not caught cheaply later — goes to the owner, with the alternatives laid out
  and the lookup done;
- **the rest** is decided by the agent after laying out the alternatives and the sources, and listed.

Risk is read from reversibility and blast radius: how much other work rests on the choice, and whether an error would
be caught cheaply by a test or a review or found late in use. A point that is costly to get wrong but would be caught
cheaply is **high-stakes**: the agent decides it, with the blind check of D10. Confidence only narrows: a point the
agent can decide only with low confidence goes to the owner, and no confidence moves a gate-1 point to the agent.
Difficulty adds no route: the measured overturns follow taste and framing, and whether difficulty should add a check
of its own is not measured.

### D06 — A point resting on a model, math, a pattern or an architecture is checked at external sources

`Decision-ID: ADR-0038/D06`

What the model remembers is a lead for the search, never the source. A point that rests on a model, math, a
development pattern or an architectural choice is checked against several sources read outside the session, and
deliberately against the competing ones: rival concepts, the standards that apply, and how the leading players solved
it. The record names each source read, with its link, and what the competing ones say. This extends
`pipelines/knowledge-lookup.md` from math questions to every such point.

### D07 — The decision ledger replaces the card for every decided point

`Decision-ID: ADR-0038/D07`

Each point decided at gates 0 and 2 is one line:

```
- D-<code> — <the choice> — <why, one sentence> — source: <record or link> — rejected: <option>: <why>
  — confidence: high|medium — reversible: <how to undo> [— stakes: high — checked: <reader>]
```

The `rejected` field is required; a point with no real alternative is a gate-0 fact. A high-stakes line (D05) adds its
blind reader (D10). A reply carries its ledger under **Decided**, above the `Needed from you` block, which keeps only
what D04 and D05 send to the owner and what D10 leaves split. The owner vetoes a line by its code. A settled or
practice line the owner does not veto stands, as Apache's lazy consensus lets a proposal stand when no one objects;
taste and high-risk points are never lines, so silence never decides them, and gate-1 points and actions keep their
explicit answer. The one exception is a class the owner moved to deciding by approving a promotion (D13): its points
become lines, and each such line names the promotion. A vetoed line re-enters the gates with the veto as new evidence,
and the decision taken in its place is a new line, under a new code, that names the vetoed one. The ledger is a
record: it lives where the work's decisions live — the checkpoint, the task's decision comments, the design's decided
rows — and gate 0 reads it next time. A specification carries its ledger as its decisions section; how it is accepted
is D12.

### D08 — What reaches the owner is asked well

`Decision-ID: ADR-0038/D08`

An item that reaches the owner opens with its context — **where the problem shows** (the file, the command, the step,
the case where it bites) and **what it is about**, checkable without the conversation — and names the gate that sent it
and what the agent already looked up. Then: plain words, one concrete example per option, the design pass done, one
item per decision, the sources of D06 where they apply. A request to accept a text shows the whole text; interdependent
choices are one design with compared variants, not split into questions. An item carried from an earlier reply is
listed again only when something material changed; otherwise it stays in one pending list.

### D09 — The gates bind a delegate and an autonomous run, through the head

`Decision-ID: ADR-0038/D09`

A delegate decides gate-0 and lower-risk gate-2 practice points itself and lists them in its report with the ledger's
fields and without codes; it reports taste, high-risk and gate-1 points as options. Both its decided points and its
questions pass gates 0–2 again in the head session, which gives the codes, before anything joins the owner's block, so
a delegate's uncertainty never reaches the owner raw. An autonomous run
decides and lists the same, records taste, high-risk and gate-1 points where the owner reads them — the pull request,
the task — and goes on only along work that does not rest on them. Today's rule — every consequential choice
reported back as options — carried the same avoidable load from the delegate's report to the owner.

### D10 — A high-stakes practice decision is checked blind

`Decision-ID: ADR-0038/D10`

A gate-2 line the agent marks high-stakes is checked by a reader that sees the question, its options and the sources,
but not the producer's choice — `second_opinion --question` (C251), its reader chosen as
[0024](0024-second-opinion-by-model-priors.md) chooses a second opinion; the line names the reader and says when it
was of the producer's own family and the check therefore weaker. Where several checks disagree, one reconciler with a
clean context gives the verdict, and the point goes to the owner if it still splits.

### D11 — The gates run in shadow before they bind

`Decision-ID: ADR-0038/D11`

Before the merged rule replaces today's carriers, the ledger runs beside the cards for a measured cycle: the agent
still asks, and shows the line it would have written. The cycle counts per class the lines the owner would have
vetoed, the late catches and the rework. A blind re-rating of a stratified sample of past items — about 150, rare
authority cases included, rated from the text and records available before the answer by two model families under a
written rubric, the owner adjudicating a subset — runs alongside. The gates bind when the shadow cycle's veto rate per
class is at or below the measured overturn of its class (gate 0 ≤ 12%, practice ≤ 9%); a class above it stays asked.

### D12 — Choices are accepted by package, except the classes asked one by one

`Decision-ID: ADR-0038/D12`

A specification or an ADR carries its choices as ledger lines, each with its sources and rejected options, and the
owner accepts the package in one reading, vetoing lines by code. Consequential choices in **math** and **data shape**
are accepted this way; the guardrail's "the owner's, accepted before implementation" is read per package.

Some classes are always asked one by one, each as its own item, never as a ledger line: they start as
**architecture** and **security**, in the owner's words "a number of decisions always one by one: architectural ones,
security, perhaps others will be added later". The list is data: akmon ships the two, and a project's record adds to
them under `[decide] one_by_one` in `.akmon.toml`; a project, a model or a learned decider may add a class and never
remove one. A point of such a class goes to gate 1 (D04) whatever source would settle it; the source becomes its
recommendation.

### D13 — `question.route`: how the routing runs through veta

`Decision-ID: ADR-0038/D13`

The routing is a point of veta from the start, so a change in veta shows in akmon at once while both are developed.

- **The point** is akmon's, shipped as data in its host adapter (ADR 0034/D20): question *which way does this point
  go*, answer `choice` of `decide`, `ask`, `taste`; it reads `facts` and `text`; policy `propose`, stakes `high`.
- **The host adapter** A97 builds is the smallest that serves this one point: the point's file, the ask through veta's
  library in Python and in its node package, the outcomes, the guard below and the fallback table. The rest of the
  host stays with the host design: the record store over the trackers and harvest, the `launcher` adapter, the
  session-start status line, store paths at akmon's levels beyond `local`, and the other points.
- **What the agent states.** The skill runs D02–D05 and sends one ask: `facts` — `class` (one of `settled`,
  `practice`, `taste`, `high_risk`, `low_confidence`, `authority`, or a one-by-one class such as `architecture`),
  `source` (the record path or the link that settles it, empty if none), `action` (`yes` for a `G-` item); `text` —
  the premise sentence of D02 and the question; `artifact` — the task id (ADR 0036/D01).
- **The rule** is a `table` over the fact `class`: `settled` and `practice` → `decide`; `taste` → `taste`; every other
  class, and any class not in the map, → `ask`. veta's rule kinds — `constant`, `threshold`, `match`, `table` (veta
  `src/veta/rules.py` at 797e1eb) — test one fact each, so the gates' order stays in the skill and the rule maps the
  class it reached.
- **The host's guard.** Every veta answer carries `rule_answer` beside `answer` (veta `schemas/answer.schema.json`
  at 797e1eb). For an `authority` point, an action, or a one-by-one class, the host uses `rule_answer` whatever the
  champion answered; elsewhere it uses `answer`.
- **What a learned answer may do.** Outside gate 1 and the classes asked one by one, a promoted learned answer may
  change the rule's answer both ways: toward asking (`decide` to `ask` or `taste`) and toward deciding (`taste` or
  `ask` to `decide`). A learned champion reaches `answer` only through veta's review cycle, which promotes on external
  labels alone and only proposes for a hand-written point (veta `docs/spec.md` R9, R10.3 at 797e1eb), so the owner
  approves each promotion. The weak spot: taste was overturned in half the measured cases, so a promotion toward
  deciding shows its evidence by class — the class's labels, vetoes and overturns — before the owner approves it.
  ADR 0034/D21's "automatic selection only narrows" does not bind here: it governs the choice of a dispatch — the
  carrier and the model — within what the binding and the style permit, while `question.route` chooses no dispatch,
  and every widening it makes is an owner-approved promotion, not an automatic selection.
- **Until veta's review cycle lands, the rule answers.** At veta's commit 797e1eb the command line has only `ask` and
  `outcome`; the review cycle (veta `docs/spec.md` R8–R10), the pending list (R15) and harvest (veta `docs/design.md`
  §6.3) are specified and not built. Until they land, no champion is promoted: `answer` equals `rule_answer`, and the
  host only collects the labels below.
- **The labels**, sent as `veta.outcome` (veta `schemas/outcome.schema.json` at 797e1eb): a vetoed ledger line → `ask`,
  source `owner`; an asked item whose recommendation the owner overturned or reframed → `ask`, `owner`; a taste item
  answered with another option → `taste`, `owner`; a package accepted explicitly → `decide`, `owner`, for each of its
  lines; an asked item accepted as recommended with nothing added → `decide`, source `delegate` — inferred, so evidence
  that never promotes (veta `docs/spec.md` R15.3). Silence sends no outcome: an unvetoed line stays unlabelled.
- **Where the records live.** veta journals the ask and its outcome in akmon's `local` store and keeps no case text
  (veta `docs/spec.md` R6.2). The ledger line itself is recorded at its artifact (D07), where veta's harvest reads cases
  once the host's record store exists (veta `docs/design.md` §6.3 at 797e1eb).
- **Where veta is absent** — a mounted mode with no package installed — the host answers by the same table, as
  ADR 0034/D20 says every point does; the reply's **Decided** heading says "routed by the rule alone", and no outcome
  is sent. The skill works the same.
- **The dependency** is ADR 0034/D20's: the manifests take veta by a git reference until it is published. A developer
  who works on both installs their own veta checkout in editable form, untracked, so a change in veta reaches akmon
  without a commit; nothing tracked names the local path.

## Rejected alternatives

- **A risk × difficulty grid** (simple-and-risky to the owner, hard-and-low-risk to the agent): the measurement found
  taste overturned in half the cases while mostly low risk; difficulty was not measured against overturns, while taste
  and framing explain most of them.
- **Keep every point a card** (today): by one rater, with the answer in sight, about 70% of the measured asks would have
  been decided, with an 11% overturn and no irreversible wrong option; the cards cost the owner every round.
- **Decide everything and report** (no gate 1): Apache keeps votes for releases and committers, Amazon keeps one-way
  doors slow; an outward or irreversible act cannot be vetoed after the fact.
- **Taste decided by the agent at low risk:** 14 of 28 overturned, 9 for a wrong option.
- **Silence keeps every line, taste included:** silence is consent only where the line is reversible by construction;
  a taste guess costs rework half the time.
- **One named decider for every decision** (RAPID read literally): returns to today's load; the gates keep the owner
  the decider for gate-1 and taste points and make the agent the recommender whose line stands otherwise.
- **Every consequential choice asked one by one** (today's guardrail read per question): the measured load, and the
  owner's repeated "cite sources"; kept only for the classes of D12.
- **Math and data shape asked one by one too:** the owner named architecture and security; math and data shape are
  accepted in the package with their sources.
- **The routing kept in akmon until the rule has run a measured cycle** (D-A97-VETA (a)): one move later, and a change
  in veta would not show in akmon while both are developed.
- **The whole host adapter before A97's routing** (D-A97-VETA-HOST (b)): the host design would have to be written and
  accepted first, and A97 would wait on work outside it; **no adapter, the skill's table only** (c): the owner chose
  veta from the start.
- **A learned answer only toward asking** (D-A97-LEARNED-SCOPE (b)): learning would catch misroutes but never lower
  the load; **a learned answer only shown, the rule deciding** (c): veta would learn and never act. Both ways is safe
  enough because each promotion is the owner's, with its evidence by class.
- **A fixed list of one-by-one classes:** the owner expects more; a list a project cannot extend would need an akmon
  release for each.
- **The gates bind at acceptance with no shadow cycle:** the shares were rated with the answer in sight (κ = 0.19);
  binding first would measure the rule on the owner's own rework.

## Reconsider when

- The shadow cycle shows a class's veto rate above its measured overturn: that class goes back to being asked.
- A framing miss caught at review proves much costlier than one caught at the question: the framing check gains a
  reader of its own.
- The owner adds a class to be asked one by one, or a learned decider's vetoes show a class misrouted: D12's list
  grows.
- A promotion toward deciding is followed by vetoes in its class above that class's measured overturn: the promotion
  is withdrawn, and the class may go back to moving only toward asking.

## Consequences

- A reply gains a **Decided** ledger above `Needed from you`; the block narrows to gate-1, taste and high-risk items.
- A specification's decisions section is its ledger, with sources and rejected options per choice.
- A check reads a reply's ledger lines and request items by their fields (the specification's R1–R3).
- The carriers named in D01 lose the merged text and keep a pointer; the learning skill turns a repeated answer into a
  rule candidate and counts vetoes per class.
- The routing is a veta point, `question.route`, from the first athlos that builds it; akmon gains its smallest host
  adapter for that one point (D13), and the rest of the host — the record store over the trackers, harvest, the
  launcher, the session-start line, the other points — stays with the host design.
- `.akmon.toml` gains `[decide] one_by_one`, which adds to the shipped architecture and security.
