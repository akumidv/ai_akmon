# A97 — the question load: what an agent asks the owner, and what it needed to

Task: A97 ([design](../../docs/design/owner-questions.md)). The material it was measured on was local and is not kept;
this file keeps the observations.

## Question

Across work styles and harnesses, how many of the points an agent puts to the owner did it need the owner for — and
which of the rest were already settled, checkable, settled by practice, or had only one viable option?

## How it was measured

The corpus was the session transcripts of akmon and of the owner's other projects, in Claude Code, Qwen Code and Codex:
about 1,500 request rounds, a round being an assistant message asking the owner something (a `Needed from you` block,
or coded items with options or a recommendation) and the owner's next message. A deterministic count gave items per
round and the owner's answers by pattern. Two raters then labelled each decision item — its class (already decided,
single viable, fact-checkable, industry practice, owner preference or taste, owner authority), the quality of its
alternatives, the risk and difficulty of a wrong answer, the owner's response, and whether a careful agent needed the
owner. The first rater was a Qwen model (qwen4-35b-a3b-swift, Qwen Code 0.30.6 headless), which labelled 352 request
rounds of akmon, alatyr and azvedi (632 items); the second was an Opus model, which labelled all decision items of
akmon, alatyr and azvedi and a stratified sample of the other projects (375 items), without reading the first rater's
labels until its own were written. One akmon session was also hand-checked: its 23 request items were labelled and then
read against the session's earlier answers, the records and the owner's later replies. Two independent readings drew
conclusions from the facts without seeing each other's, and a synthesis of both was reviewed by Codex.

## Observations

### The deterministic count

- **akmon.** 325 request rounds carry 425 decision items and 334 action items. 170 rounds have an owner answer; of those
  7 are "all as recommended", 47 a short answer by item code, 24 a long answer (over 600 characters), 17 carry words of
  pushback ("why", "already decided") and 17 carry the standing request for sources, industry practice or best
  practice.
- **alatyr.** 19 rounds, 26 decisions, 23 actions, 9 short answers by item code.
- The first rater's corpus was 352 rounds: akmon 325, alatyr 19, azvedi 8.

### The first rater (Qwen)

It labelled 632 items in 174 of the 352 rounds (long rounds only partly): 381 decisions or questions and 251 actions.

| Class | Items | Needed the owner |
|---|---|---|
| owner preference | 245 | 244 |
| owner authority | 37 | 37 |
| single viable | 34 | 0 |
| already decided | 24 | 0 |
| industry practice | 21 | 2 |
| permission | 15 | 15 |
| fact-checkable | 5 | 0 |

- 83 of 381 decisions (22%) did not need the owner by its reading (alatyr 42%, akmon 22%).
- Alternatives: 295 real, 38 single, 28 straw men, 20 none.
- Risk and difficulty: 308 of 381 low risk; 181 low risk and low difficulty; 23 high risk.
- Of 209 answered decisions: 130 (62%) took the recommendation, 51 reframed, 16 chose another option, 12 added a
  standing instruction.

**Gate simulation on its labels (decisions).**

| Gate | Decisions | Answered: recommendation / reframed / other / policy |
|---|---|---|
| gate 0, settled: decide and list | 84 | 40 / 7 / 1 / 2 |
| gate 1, authority, permission or high risk: ask | 58 | 16 / 11 / 3 / 1 |
| gate 2, low risk: decide and list | 204 | 64 / 29 / 11 / 6 |
| gate 2, medium risk: ask | 35 | 10 / 4 / 1 / 3 |

Under the gates 288 of 381 (76%) would be decided and listed. In the low-risk gate-2 group the owner reframed or
overturned 40 of 110 answered (36%); in gate 0, 8 of 50 (16%).

### The second rater (Opus): corpus and filtering

| Set | Records | Used as asks | Labelled |
|---|---|---|---|
| akmon, alatyr, azvedi | 392 | 246 decisions (akmon 220, alatyr 26) + 146 actions | all 246 decisions; the 146 actions counted by response only |
| the owner's other projects | 1207 | 525 (records with options or a recommendation) | a stratified random sample of 129 |

- azvedi has no coded ask in this corpus, so "akmon, alatyr and azvedi" here means akmon and alatyr.
- For the other projects the parser over-collects question cards, so only records with a non-empty option list or a
  recommendation were kept (525 of 1207). The sample is about a quarter of each large project and a minimum for the
  small ones; figures for it are sample figures, about plus or minus 8 percentage points at 95%.
- Each record was read in a compact view: the gist and rationale up to about 260–380 characters, each option up to
  about 170, the recommendation up to about 170, and the owner's answer up to about 330. For akmon items, the settling
  source (an accepted decision block, a guardrail, an earlier answer) was named from the record text and checked
  against the repository rules loaded in context; not every decision file was opened.
- Response taxonomy: one added value, "no recommendation chosen", marks a card in the other projects where the owner
  picked an option but the card showed no recommendation (15 of 129).

### The second rater: headline numbers

| | akmon, alatyr, azvedi (246) | other projects, sample (129) | Together (375) |
|---|---|---|---|
| **should ask = true** | **62 (25%)** | **46 (36%)** | **108 (29%)** |
| already decided | 50 (20%) | 15 (12%) | 65 (17%) |
| single viable | 69 (28%) | 42 (33%) | 111 (30%) |
| fact-checkable | 8 (3%) | 5 (4%) | 13 (3%) |
| industry practice | 55 (22%) | 23 (18%) | 78 (21%) |
| owner preference | 22 (9%) | 18 (14%) | 40 (11%) |
| owner authority | 42 (17%) | 26 (20%) | 68 (18%) |
| alternatives: straw man or single | 80 (33%) | 37 (29%) | 117 (31%) |
| risk high / medium / low | 4% / 33% / 63% | 5% / 37% / 57% | 5% / 35% / 61% |
| response: accepted recommended | 148 (60%) | 49 (38%) + 15 no recommendation | 197 (53%) |
| response: added policy | 20 (8%) | 18 (14%) | 38 (10%) |
| response: chose other | 20 (8%) | 7 (5%) | 27 (7%) |
| response: reframed | 18 (7%) | 13 (10%) | 31 (8%) |
| unanswered | 40 (16%) | 27 (21%) | 67 (18%) |
| framing miss | 26 (11%) | 15 (12%) | 41 (11%) |

By this rater about seven asks in ten did not need the owner: 51% were settled already (decided, single viable, or
checkable), and a further 21% were standard engineering choices that a practice or a source settles. Where the owner
answered, he took the recommendation in 72% of the akmon, alatyr and azvedi answers (148 of 206).

**The split separates the overturns.** Overturned means the owner chose another option or reframed the question.
- Items marked as not needing the owner were overturned in 11 of 155 answered cases (7%) of akmon, alatyr and azvedi,
  and 10 of those 11 were framing misses.
- Items marked as needing the owner were overturned in 27 of 51 (53%).
- In the other projects' sample the split is weaker: 13 of 69 (19%; 9 framing misses) against 7 of 33 (21%). There the
  "settled-looking" questions often rested on a wrong premise about data or ownership.

**Actions (146, akmon, alatyr and azvedi), by the owner's answer**

| Answer | Count |
|---|---|
| go-ahead or done ("yes", "record it", "moved it", "deleted it") | 46 |
| conditional or other | 39 |
| not named in the next answer | 43 |
| no answer at all | 14 |
| declined or deferred | 4 |

"Record it" alone appears 15–17 times: a go-ahead to record what had just been accepted.

### Agreement between the two raters

Overlap: 158 of 246 decision items of akmon, alatyr and azvedi (the first rater's run lost some rounds). Where an item
had several listings, the first rater's listing at the item's first round was matched.

| Field | Raw agreement | Cohen's kappa |
|---|---|---|
| class (7 against 6 values) | 36% | 0.26 |
| class collapsed to ask / not-ask (preference, authority, permission = ask) | 51% | 0.19 |
| should ask | 51% | 0.19 |
| response | 68% | 0.50 |
| alternatives | 62% | 0.17 |
| risk (second rater high against first rater high) | 92% | 0.29 |

**Where they disagree, and how.**
- **The first rater sends settled questions to the owner.** Of the 158 items, 67 that the second rater labelled
  industry practice (27), single viable (25) or already decided (15) the first labelled owner preference. On should-ask
  the disagreement is one-directional:
  - first rater true, second false: 76;
  - second true, first false: 2;
  - both true: 34; both false: 46 (29% of the 158);
  - the first marks 70% as should-ask; the second marks 23%.
- The first rater judged "from the text shown". A question that offers two options looks to it like a genuine choice.
  The second rater counted an option as a straw man when the agent's own weak-spot line disqualifies it ("the check
  would pass an unready athlos", "violates an accepted rule"), and counted an item as decided when the agent's own
  rationale cites the rule that decides it. This disagreement is the very pattern the owner complains about.
- **Response.** Most disagreement is the second rater's "accepted recommended" against the first's "unanswered" (23).
  The owner often answered a block in a later message ("all as recommended", "all others per recommendation"); the
  first rater, seeing one round, marked those unanswered.
- **Risk.** The first rater's scale has two levels, the second's three. The second's medium covers 33%, which the first
  splits between low and high. Both rarely use high.

### Re-asks

**akmon and alatyr** (decision listings with text):
- 246 items, 318 listings; 46 items (19%) listed more than once.
- 23 were re-argued: rewritten substantially, the similarity between consecutive listings below 0.6 at comparable
  length.
- 17 were carried unchanged (similarity 0.6 or more) and 6 carried shortened ("short — full reasoning above").
- 11 were listed again after an owner answer that named them. The usual reason was a reframe ("describe it again",
  "did not understand"), which produced a new version.
- Extremes: one item about a writer was listed 7 times (the answer: "did not understand about the checkpoint"); one
  module's name, 6 times; one verification split, 5 times (the answer: "exceptions are bad, analyse the rule again");
  one acceptance item, 5 times, and it was never answered on its own subject.

**The owner's other projects** (all 525 asks):
- 94 items listed more than once: 56 rewritten, 24 carried unchanged, 14 carried shortened.
- 25 were listed again after an answer naming them.
- A coarser count that also includes mentions without options gives 220 items listed more than once.

Most re-asks are not stubbornness. The first version was too terse or framed around the wrong thing, and the owner had
to ask for a fuller one: the framing-miss cost again. The carried items (41 across both sets) add listing load without
new content.

### Recurring owner additions

Counts are from a regular expression over the owner's lines naming an item, after stripping the codes themselves;
numbers are lower bounds.

| # | Addition (owner's words, paraphrased) | akmon, alatyr, azvedi | Other projects (525) | Candidate standing rule |
|---|---|---|---|---|
| 1 | "Find the sources / how it is done in the industry; cite them, write the rejected variants" | 3 (+9 in full answers) | 22 (+27 in full answers) | A technical convention or format decision states the industry practice and its sources, the rejected alternatives and why, before it is proposed, and records them with the decision. |
| 2 | "Did not understand / describe in more detail / why / explain the point" | 5 | 28 | Each item opens with the problem in plain words and a concrete example; an option is never only a code name; the context the owner may not know is carried inline. |
| 3 | "Analyse deeper / finish the design / look at alternatives" | 7 | 11 | Before asking, the agent does the design pass itself: alternatives with cost and weak spot. |
| 4 | "Record it" — a go-ahead to record what was just accepted | 17 | 4 | Recording an accepted decision follows from the acceptance; it is not a separate action item. |
| 5 | "Look at an example / my practice in X, but do not mention X" | 8 (+5) | — | Owner-provided practice is used as industry practice; its origin is never named in the records. |
| 6 | "Check at least one case by hand" (accepted reference numbers, data) | 1 | 5 | When reference numbers change, one case is cross-checked by hand before the change is proposed. |
| 7 | "Do not ask again what I already answered; check the comments and the session" | 2 | 1 (+1) | Before listing an item, search earlier answers, tracker comments and decision records. |
| 8 | Scope widening: "this is a general approach, not only skills"; "other processes will use routing too" | about 6 | about 10 | Ask about the general rule, not the instance, when the answer would hold for a class. |

### Testing the owner's criterion: the gates on the second rater's labels

The gates applied to its labels:
- **Gate 0, settled.** Class already decided, fact-checkable or single viable. The agent decides and lists the decision
  with the source that settles it.
- **Gate 1, authority.** Class owner authority: irreversible, outward (publish, tracker, merge, release number),
  privacy or legal, or a change to an accepted decision block or guardrail. The agent asks.
- **Gate 2, remaining.** Industry practice and owner preference by risk: high risk asks; low or medium decides with
  sources and rejected alternatives. The taste sub-group (owner preference) is reported separately, because it behaves
  differently.

| Gate | akmon, alatyr, azvedi | Other projects, sample | Together | Owner's response where answered | Overturned | of which framing miss / wrong option |
|---|---|---|---|---|---|---|
| gate 0 settled: decide and list | 127 (52%) | 62 (48%) | 189 (50%) | 116 accepted, 12 policy, 10 no recommendation | 19 of 157 (12%) | 15 / 4 |
| gate 1 authority: ask | 42 (17%) | 26 (20%) | 68 (18%) | 27 accepted, 7 policy | 16 of 52 (31%) | 8 / 8 |
| gate 2 high risk: ask | 3 (1%) | 5 (4%) | 8 (2%) | 1 accepted, 3 policy | 3 of 7 | 1 / 2 |
| gate 2 low or medium, practice: decide with sources | 54 (22%) | 19 (15%) | 73 (19%) | 46 accepted, 11 policy | 6 of 64 (9%) | 5 / 1 |
| gate 2 low or medium, taste | 20 (8%) | 17 (13%) | 37 (10%) | 7 accepted, 5 policy | **14 of 28 (50%)** | 5 / **9** |

1. **About 70% of today's asks** (gate 0 plus gate 2 practice: 262 of 375) would have been decided by the agent. Deciding
   alone would have been overturned in 25 of 221 answered cases (11%).
   - 20 of those 25 overturns were framing misses, not wrong options. The agent misread a premise: the purpose of the
     local layer; "Python is always present"; a card in one of the other projects claiming which component owns a piece
     of behaviour; another assuming a field the reference table does not have.
   - Or the owner wanted the rule widened (two items) or wanted a deeper design (two items).
   - There were 5 wrong-option cases in these groups, and none was irreversible; whether a framing miss is caught as
     cheaply at the next review as at the question was not measured.
2. **Gate 0 contains its own correction.** In one akmon item the agent proposed an exception to an accepted decision (no
   JavaScript twin yet); the owner chose the full twin, which is what the accepted decision says. A gate that reads
   accepted decisions as binding picks the owner's answer without asking. The opposite happened once: in an item about
   where specifications live, the agent kept an accepted decision and the owner chose to change it. A settled item still
   goes on the decided list, so the owner can overrule it there.
3. **Taste does not fall through to "decide yourself".** For names, scope and priority, the owner chose another option
   in half the answered cases:
   - names: a module's name, an engine's name, a set of names;
   - format: TOML to YAML for a new package;
   - scope: the scope of a decider set, the engine's trunk, and release scopes in the other projects.

   Risk against difficulty does not capture this, because the cost of a wrong guess here is rework, not harm.
4. **Gate 1 overturns split evenly** (8 framing, 8 option). These asks were justified, but half were poorly framed: six
   grounds bundled in one item; id formats asked before the industry survey (two items); a whole stage table offered as
   a/b (a block of stage questions, where the owner raised this very complaint).
5. **A conflict with a rule already in force.** The guardrail says "consequential choices in math, data shape or
   architecture are the owner's". Read literally, it sends every practice-settled item about math or data shape to the
   owner, and the owner keeps adding "cite sources". Applying the owner's criterion would mean placing this acceptance
   at the specification or decision-record review: the owner accepts the decided package, with its sources and
   rejected alternatives, rather than question by question. That amendment is the owner's to make; it was reported, not
   decided.

**Stage view.** The stage was inferred from keywords in the item text, so this is coarse.

| Stage | akmon, alatyr, azvedi asks | Other projects' asks (525) | should ask: first set / second set sample |
|---|---|---|---|
| analysis / design | 68 | 242 (390 listings) | 25% / 26% |
| specification | 57 | 47 | 32% / 15% |
| release / landing | 52 | 117 | 33% / 36% |
| review | 40 | 56 | 10% / 67%¹ |
| implementation | 29 | 63 | 21% / 45% |

¹ In the other projects "review" items are mostly "run and publish a review on the review request" — outward actions,
hence gate 1.

Where most of the questions come from:
- **Analysis / design** carries most of the questions in both sets, and in the other projects the most re-listing (1.6
  listings per ask).
- **Specification** is where akmon asked most items per decision. These were text choices that a specification review
  could accept as a whole.
- **Review** findings in akmon and alatyr (the alatyr review block) were almost all single-viable fixes, accepted 15 of
  15 answered. They need a list, not a question.

### The hand-checked akmon session

One session's 23 request items, labelled and then read against the session's earlier answers, the records and the
owner's later replies:
- already answered — by the owner's own sketch, an earlier answer, or an accepted rule: 5;
- single viable, or settled by a check or practice (a licence matching the owner's other repository, registry
  availability of a package name, a packaging fact re-argued instead of resolved, an option rejected inside the same
  item): 6;
- genuine preference, low risk — could be decided and listed: 3 (in one of them the owner chose the option not
  recommended);
- the owner's by authority or high risk (changes an accepted decision, privacy, a dependency contract, an acceptance of
  a decision block): 4;
- actions: 5.

So 4 of 18 decisions needed the owner, 11 were rhetorical, and 3 could have been decided and listed. Two further misses
the gates would not catch were framing misses: a rename asked too narrowly (the owner widened it), and a scope question
accepted but redirected (study an example first).

## Limits

- **Reading strategy.** The second rater is one annotator of the same model family as the asking agent, reading
  truncated text; labels for long items rest on the first lines of each option. The comparison with the first rater
  shows how much the labels depend on reading strategy (kappa 0.19 on should-ask).
- **The owner's answer was visible.** Both raters saw it while labelling, so every share is an upper reading.
- **Circularity.** The gate test is partly circular: the gates are applied to the second rater's own class and risk
  labels, and the only external signal is the owner's response. "Accepted" can mean trust, not that the question was
  unnecessary, and "unanswered" (18%) is uninformative.
- **Settledness** was checked against the repository only for akmon, and only by the sources the item itself cites or
  the rules in context; not every decision file was opened. For the other projects there is no repository check:
  "already decided" there means the card itself cites the rule.
- **Sampling.** The other projects' sample is a quarter of their asks (129 of 525): about plus or minus 8 points on
  shares, small cells in the gate table (gate 2 high risk: 5). The taste and high-risk cells are small everywhere.
- **Answer attribution** comes from the dataset's parser. Block answers ("all as recommended") are sometimes not linked
  to items; they were attributed where the text was visible, which may slightly overstate acceptance.
- **Stage classification** is keyword-based and conflates outward review publication with review findings.
- **The risk scale** differs between the raters (three levels against two), which lowers kappa on risk and on the
  collapsed class.
- **The first rater's own limits.** One model; a lenient "owner preference" class (it took naming and scope as
  preference even where a policy was set); "unanswered" includes rounds answered later; its corpus is dominated by
  akmon (325 of 352 rounds); long rounds were only partly labelled.
- **Scope of the corpus.** azvedi contributes no coded asks to the second rater's set; one owner and one workflow
  standard throughout.
- **Codex review corrections to the synthesis.** The 29% joint "not needed" is agreement between the raters, not a
  floor. No calibrated point estimate of the avoidable share exists. The framing flag was true for 34 of the 41
  reframed-or-other responses, not for all 41. Framing misses are most of the decide-alone overturns but a minority
  among taste and high-risk items.
- **What would settle the largest doubt:** a blind re-rating of a stratified sample from the text available before the
  answer, by two model families under a written rubric, the owner adjudicating a subset; then a prospective shadow
  ledger counting vetoes, late catches and rework per class.

## Verdict

**The load is real and largely avoidable, but its size is not yet measured blind.** Settled and single-viable items
should be decided and listed; practice items decided only after an external lookup; taste and authority asked; and
the main residual error — a question framed on the wrong thing — needs its own check before any gate.
