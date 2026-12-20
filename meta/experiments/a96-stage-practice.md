# A96 — the stage practice: how task solving was split into stages and roles in real sessions

Task: A96 ([design](../../docs/design/staged-task-run.md)). The material it was measured on was local and is not kept;
this file keeps the observations.

## Question

In real work, how was solving a task split into stages and roles; where did one agent's judgement end; how did
independent checks, hand-offs and the end of a stage actually work; and where did the owner's time go?

## How it was measured

The corpus was the session transcripts of akmon, alatyr and azvedi and of the owner's other projects: 100 sessions,
1,001 delegations from head sessions, 444 real owner turns (those about roles, stages, review, sessions and hand-offs)
and the calls to other harnesses. A first analysis profiled every delegation (a script set the default kind from the
agent's tier and refined it from the description; every description was then read), traced the stage boundaries in the
transcripts, and classified the owner's interventions (overlapping classes from regular expressions, checked by
reading every real owner turn, those of the other projects cut at 380 characters). Specific episodes — review packs,
the protocol with a driven implementer session on another harness, the briefs of one large akmon change, compaction
triggers — were found by searching the full transcripts, not by reading them whole. A second, independent reading drew
conclusions from those facts alone, and a synthesis of both was reviewed by Codex.

## Observations

### The data

| Corpus | Sessions | Delegations | Owner-turn events | Cross-harness shell events |
|---|---|---|---|---|
| akmon, alatyr and azvedi | 31 | 178 | 205 (58 are compaction summaries) → 147 real, 146 owner | 100 (about 8 real launches) |
| the owner's other projects | 69 | 823 | 593 (242 compaction summaries) → 351 real: 298 owner + 53 machine-sent | 154 (5 real launches; most second opinions ran through a tool, see "Independent judgement") |
| Together | 100 | 1001 | 444 owner turns | — |

- **Pinned models** come from agent frontmatter: explorer, mechanic, validator and ledger run on haiku, implementer on
  sonnet, reasoner, auditor and per-axis review lens on opus. The models the subagent transcripts of akmon actually ran
  on confirm these pins: implementer 63 sonnet, explorer 39 haiku, auditor 5 opus. A built-in general-purpose agent
  inherits the session's model.
- **"Machine-sent"** means user turns that an orchestrator session typed into another session, or a pasted reviewer
  brief: 29 and 19 are task messages to two Qwen implementer sessions in two of the other projects, and 5 are reviewer
  briefs.

### Delegation profile

**By kind**

| Kind | akmon, alatyr, azvedi | the owner's other projects | Together |
|---|---|---|---|
| implement (implementer tier) | 37 | 209 | 246 |
| explore / summarize (haiku) | 48 | 115 | 163 |
| doc-sync / mechanical (haiku) | 25 | 90 | 115 |
| **check**: review, lens, ledger, audit, second opinion, verify-claims | **13** | **134** | **147** |
| fix-after-check: an implementer or mechanic fixing findings | 12 | 78 | 90 |
| design / analysis draft (reasoner, opus) | 6 | 55 | 61 |
| validate / gates (haiku) | 5 | 25 | 30 |
| probe / measure | 14 | 7 | 21 |
| message to a running agent (SendMessage) | 17 | 73 | 90 |
| message **to another session** (SendMessage over a session socket) | 0 | 24 | 24 |
| other general-purpose | 1 | 13 | 14 |
| **Total** | 178 | 823 | 1001 |

- **Share of checks.** In akmon, alatyr and azvedi, 13 of 178 delegations (7%) are independent checks. In the other
  projects it is 134 of 823 (16%), and 26% if the 78 fix rounds those checks caused are counted with them. The busiest
  of the other projects had 64 checks of 233 delegations (27%).
- **By pinned model.** akmon, alatyr and azvedi: haiku 79, sonnet 54, opus 12, inherited 16. The other projects: sonnet
  259, haiku 250, opus 167, inherited 50. The opus share rises from 7% to 20% in the other projects because the
  per-axis review lens is pinned to opus. Explicit per-call model overrides are rare: 15 in the other projects (mechanic
  to sonnet 6, explorer to sonnet 2, lens to opus 2, general-purpose to sonnet or opus 5), and 0 in akmon, alatyr and
  azvedi.
- **By harness.** 996 of the 1001 delegations come from Claude Code head sessions. Qwen head sessions delegated 5
  times, all to explore or generic agents. When Qwen appears in the pipeline, it is as a driven implementer session
  (shape three below) or as a second opinion. It never orchestrated.

**Independent checks of another agent's output**

| Check form | akmon, alatyr, azvedi | the owner's other projects |
|---|---|---|
| Same-family reviewer subagent (general-purpose or reasoner "independent critique") | 6 in akmon (reviews and re-reviews of one change), 1 in azvedi | 16 (pull-request review, delta review, "verify findings") |
| Clean-context auditor (opus) | 5 | 13 |
| Per-axis review lens (opus): correctness, architecture, product-security, data-protection | — | 93 |
| Ledger of earlier findings (haiku) | — | 7 |
| Cross-family second opinion run as a CLI (codex; one qwen) | akmon: 1 codex audit; alatyr: 3 codex design-review rounds; azvedi: 4 external models, run by the owner | 37 artefact-recorded runs: 28 in one project (17 pull-request review, 8 design-review, 2 spec-review on codex, 1 pull-request review on qwen), then 4, 4 and 1 in three others. Plus 2 codex measurement verifications and 3 Claude-as-second-opinion runs launched from Qwen sessions |

In the other projects the checks cluster into **51 review passes**, where check calls of one session within 30 minutes
count as one pass. The passes cover 22 sessions and range from 1 to 10 calls (sizes 1:20, 2:14, 3:5, 4:3, 5:1, 6:6,
8:1, 10:1). A full pass is four lenses + ledger + auditor (+ codex); delta re-reviews after a fix round are two lenses.
akmon, alatyr and azvedi had 12 passes, almost all of one call.

### Stage boundaries in practice

There are five patterns. Each moves work between stages differently.

**1. Head session with in-session delegates (the common case).** One long-lived head session (the "orchestrator") does
decomposition, owner dialogue, synthesis and reconciliation. It fans out explore → reasoner draft → implementer or
mechanic → validator → check passes, and a brief is the only hand-off. These head sessions are the unit that survives.
The longest ran 19 days with 29 compactions; another had 31 compactions in 7 days; in akmon one had 8 in 19 days. In the
other projects, 16 of 69 sessions had six or more compactions.

What went wrong here:
- **Shared-tree collisions between parallel delegates.** In akmon: *"Stop editing: your fix pass is accepted, and the
  next task now owns the tree."* In another akmon session: *"213 files … are staged … Did you run `git add`?"* (a
  delegate's side effect in the owner's checkout). In one of the other projects, three zone implementers were stopped
  *"only because sibling worktrees were on develop"* and relaunched, a lost fan-out round.
- **Reports that don't match the tree.** *"Your last report repeats the earlier fix round; the tree shows no
  `reason_kind`."* The head judged by the tree, not by the report.
- **Late owner decisions pushed into running agents.** There were 73 SendMessage follow-ups in the other projects and
  17 in akmon, alatyr and azvedi. Most are "owner decided X, apply in your work now" or "review of your report:
  accepted / three changes". The implement stage stays open across decisions instead of ending at them.

**2. Head session plus owner-launched stage sessions from a brief file** (one large akmon change, a staged migration, a
multi-repository piece of work). The head writes a brief file, and the owner starts a fresh session with *"Read the
brief … and execute it in full; work only in its worktree; write the report for review to the path in Report"*. A stage
session writes a report, which the head reviews with reviewer subagents. Fix briefs follow, then a second and a third
report. In akmon one athlos took three reports (two rework rounds) and another took two. In the staged migration, nine
stage prompts were each taken by a new session (*"Take the prompt for the stage"* twelve times) and ended with a report
the owner fed back: *"Report written to the session folder. Pay attention to the findings, so they are not lost"*.

What carried the hand-off: brief + worktree + report path + the report's ready line. What went wrong:
- **The owner is the relay.** The head says: *"when the two stage sessions write that the second report is ready, tell
  me"* (repeated over four turns). The owner pastes another session's words back: *"Here is the current discrepancy it
  found"* (a brief against the athlos file's path list).
- **A decision leaks into an implement stage.** An implement session asked the owner six design-ground decisions, and
  one was already settled elsewhere: *"already solved in the orchestrator, nothing needed"*. The owner also routed items
  between sessions: *"add it to the review for the orchestrator"*.
- **Lost hand-back.** *"Your result for the target-branch follow-up did not reach me (the second hand-back was
  refused). Send it to me now."*
- **Unclear ownership of the stage.** *"Or are we running it in the first session? And here the task is local?"*
- **Multi-repository orchestration.** One session starts with *"this is an implementer session, tasks will come from
  another session; do nothing yet"*. It then reported to the orchestrator in another repository by session-socket
  messages (24 cross-session messages in four of the other projects). The owner still relayed between repositories: 19
  pasted-in outputs of other sessions in the other projects and 11 in akmon, alatyr and azvedi, for example *"Here is
  the answer on the sign: what to tell the other session: option a"*.

**3. Head plus a driven implementer session on another harness (Claude orchestrates, Qwen implements; two of the other
projects).** This is the richest stage boundary in the data. The owner asked for it explicitly: *"Execution will be in
another session on qwen. You will send it messages … check once a minute in that session whether the report file is
ready (a marker in it); when it is, review it there"* (the same text in a third project).

Protocol, from one project's stream prompt:
- The implementer edits the checkout and never commits, decides no contract, name or math, and writes questions into
  the report.
- The head writes a task file per zone and sends *"Execute <task file>"* through a terminal-session controller.
- The implementer writes a report file per zone with Result / Changes / Tests / Gate / Left / Decisions / Questions. The
  last line is exactly `=== REPORT READY ===`.
- The head polls for the sentinel and reviews. A rework round comes back as a review task file, executed on top of the
  current edits.

Outcome of the first project's stream (read from the files):
- 16 implementation zones plus one read-only audit. 9 of the 16 needed at least one rework round, 13 rework rounds in
  total, at most 3 for one zone.
- Every report ends "Done" with the gate result lines.
- Questions were concentrated in one zone: 12 in the first report, 4 + 4 in its rework rounds, 1 elsewhere.
- Not all rework was defects: at least 2 rounds carried an owner decision that arrived after the zone had started
  (*"Owner decision (final) … do not reopen"*).

The second project ran the same protocol with a similar ready sentinel: 8 steps, 6 with fix rounds, plus a review with 3
fix rounds. An earlier akmon measurement had recorded that headless Qwen in auto-edit mode had no shell and could reach
green only through the orchestrator's relay; in this interactive set-up the implementer ran its gates itself.

What went wrong:
- **Workspace friction.** *"Tell the session to work in the project, not /tmp, otherwise it asks for confirmation on
  every action"*. This prompted a mid-run *"Protocol change from the owner: drop the worktree … edit the project
  checkout directly"* in the other project.
- **The owner's permission to remove himself from the loop had to be given explicitly**: *"send to the session without
  asking; I approve managing the session, sending it messages and reading answers"*, and *"review tasks are sent
  without owner preview"*.
- **The owner ended the monitor by hand**: *"stop monitoring, I started a new session"*.

**4. Review as a gate-pack pipeline (five of the other projects).** The review stage is decomposed into independent
passes over one pack:
- per-axis lenses (opus) that each cover only their axes and report coverage even when they find nothing;
- a ledger (haiku) that re-checks the status of earlier findings at the head, "never copying an earlier status";
- a codex second opinion recorded as pack evidence;
- a clean-context auditor over the assembled pack;
- reconciliation by the head;
- the owner's go to publish.

Delta re-reviews after each fix round use two lenses. One review request went through about 7 passes in two sessions.
This is a check stage done by an agent that never saw the producing session. It existed in practice, as a tool-driven
pipeline, outside akmon.

**5. Specify → spec review → implement as separate sessions (one of the other projects).** The chain was:
- design drafting by seven parallel reasoner drafts;
- seven design lenses + an auditor;
- owner question batches 1–15;
- a second opinion on the specs (*"run the second opinion on codex"*), after the agent advised *"the second opinion is
  better run in a fresh session"*;
- spec landing (*"Stage of the deltas: set it"*);
- implementation as six zones in a new session (*"design and specifications were made, let's implement them"*), then
  the review pipeline.

Each boundary was a new session started by the owner from a checkpoint line (*"Continue the task from the checkpoint
file, line LATEST: we do the specification"*).

### Owner interventions about roles and stages

The counts are overlapping regex classes over the owner's own turns, checked by reading. The akmon, alatyr and azvedi
counts are over keyword-filtered turns.

| Class | akmon, alatyr, azvedi (146) | the owner's other projects (298) | Short examples (translated) |
|---|---|---|---|
| Decision answers by code (closing a stage's open choices) | 52 | 116 | an answer "a)" to a review decision; an answer "a)" to a fresh-session decision |
| Asks for a review, audit or re-review, or approves publishing one | 36 | 122 (25 explicit "publish") | "make the review", "publish the review", an answer to a delta-review decision |
| Asks for a second opinion or another model family | 18 | 33 | "review the design and run codex on it"; "full release PR-review in a separate session with opus, and a second opinion on codex"; "independent review on opus" |
| Routing correction (tier, model, separate agent) | 32 | 39 | "do the analysis only with simpler agents, the orchestrator session is long"; "start a separate agent over all related projects, on [another family's] model, and allow mechanical reading subagents on haiku"; "opus the main model, sonnet the implementation; second opinion on"; "check by a separate task (qwen subagent)" |
| Saves a checkpoint (before compaction or hand-off) | 12 | 49 | "save the checkpoint, I'll compress the context" (12 times in one session) |
| Asks for a prompt for another session, or relays one | 27 | 41 | "give a short brief for another session"; "describe it as a short prompt to hand to the session" |
| Pastes another session's output (relay) | 11 | 19 (4 of them side-agent notes) | "here is more from the other project's review" |
| Runs a stage from a file brief | 4 | 12 | "Take the prompt for the stage" |
| Keeps work in this session | 8 | 13 | "continue in this session, do the review" |
| Stop or out-of-scope | 10 | 15 | "I did not ask to make any decisions or to act"; "you change nothing, only review"; "do not run the independent review yet"; "I stopped the session" |
| Status of the session or its subagents | 7 | 16 | "look at the subagents, are they stuck?" |
| Context or token budget | 3 | 13 | "200 000 tokens is a recommendation, go up to 300 000 for this task"; "running on a weaker agent saves tokens significantly" |

Three owner statements are about the split itself:
- *"middle orchestrators … working in different roles: critic, advocate and head judge, to raise quality, not only to
  work in parallel by zones"*.
- In the same session, a few minutes later: *"the judge is the head orchestrator session … it can launch the auditor role
  separately and with a second opinion; that would be best"*.
- In azvedi: *"review, if there is no other strong model, can be done in an independent context by a model of the same
  family"*.

Another Qwen session of akmon adds: *"make the main thing a review of the project by different models"*.

**Side-agent notes.** In one of the other projects the owner relayed four notes from the harness's side agent into the
head session. Each one flagged the main agent overstepping a boundary on its own judgement:
- *"the main agent itself decided that an empty input value now raises an error"*;
- *"the zone prompt tells the engineer to choose a numeric bound himself … a decision you did not take"*;
- *"the stage task contradicts itself about a boundary case, and the main agent chose the interpretation itself"*;
- *"removed a warning after checking only synthetic data"*.

The owner relayed each and asked for options.

### Independent judgement: disagreements and reconciliation

- **Cross-family second opinions mostly confirm, and the head verifies them before use.** On design specs: *"of 19
  codex remarks 17 confirmed fully or partly, one pending, one rejected"*. On code: *"seven of the nine codex claims
  are confirmed by probe and two partly; none is refuted"*. Elsewhere the head dropped two codex claims, one a known
  false signal of the tool and one already settled by CI, and downgraded four to Suggestion. It also judged one codex
  run as weak independence: *"Codex worked briefly, its conclusions rest on the pack, not on reading the code, so
  agreement is weak confirmation"*. Codex claims are verified by delegates ("Verify codex findings: contract/break",
  "…: math/time", "…by probes"). The verifier sorts them into *fixes needing no owner decision, owner questions,
  rejected, duplicates*.
- **Lens against head, ledger against prior review.** In one review the head dropped an architecture-lens finding as an
  artefact of a split commit. The ledger's statuses disagreed with the prior review. The auditor found the tool had
  seeded the ledger from the wrong earlier review, which lost 21 items. The pack was rebuilt and re-audited and came
  back "pass with changes". Publishing still waited for the owner: *"you answered the questions, but not the question
  about publishing"*.
- **Multiple external reviewers of one design.** In alatyr, Claude's review and codex's review went into one file. Codex
  looked *"independently, without my conclusions"*. Three codex rounds followed design batches, the third to check that
  the batch decisions did not contradict each other. In azvedi the owner ran four models himself (*"just give me the
  prompt, I'll run it on different models"*). The head consolidated them (*"summary of three external reviews"*) and the
  owner accepted per item (*"three proposals on graphs: accepted"*).
- **Who reconciles.** Always the head session, never a separate reconciler agent, and then the owner for anything
  outward or consequential: publishing, decisions, merge. The clean-context auditor is the only agent that judges the
  *assembled* verdict, and its output goes back to the head.
- **Competition.** No case of several producers building the same task with a judge choosing. The nearest cases are a
  delegate comparing variants on real data and seven parallel reasoners drafting different design groups. The second is
  decomposition, not competition. Competition appears only as an owner idea (critic / advocate / judge).

### How stages and sessions ended

- **Compaction is the dominant session event, and the owner triggers it.** Compaction records: akmon, alatyr and azvedi
  33 manual / 3 auto; the other projects 101 manual / 3 auto (consistent with an earlier akmon measurement). The ritual
  is the agent saying *"context at the limit, checkpoint written, please `/compact`"* (35 owner turns in the other
  projects follow such a line), then the owner: *"save the checkpoint"* (61 turns), then compaction, then continuing.
- **The agent proposes a fresh session for the next stage, and the owner often refuses.** In the other projects, 23
  owner turns follow an agent proposal to continue in a new session. In at least 5 the owner explicitly keeps the
  current one, and 13 owner turns overall say "continue in this session" (*"Do it in this session"*; *"let's continue
  in this session, what is left before the merge into develop?"*). A fresh session costs the owner a relaunch and relay,
  a compaction does not.
- **Stage close is an owner decision.** Review passes close on the owner's "publish" (25) and on answers to review
  decisions (16 to a review, 9 to a re-review, 6 to a delta review, 9 post-review, in the other projects). Implement
  stages close on the owner's commit (*"committed, check it"*) and the agent's printed carry or squash commands.
  Delegates close on their report. In the driven-session pattern, the stage's end is a file sentinel the head polls
  for.
- **Stages ran past their scope.** In-flight owner decisions extended implement stages. An implement session asked
  design-ground questions. A rework round carried a new owner decision, and four side-agent notes flagged math or
  contract choices made inside an implement stage. In one akmon Qwen session the agent started making decisions in a
  materials-gathering turn (*"I did not ask to make any decisions"*).

### What the evidence shows about boundaries and where autonomy broke

**Boundaries the data shows as natural**
1. **Head session against everything else.** The long-lived head is the real unit of continuity: days, up to about 30
   compactions, checkpoints. It owns decomposition, owner dialogue and reconciliation. Every pattern keeps it.
2. **Implement against review, done by different agents.** Present in every project with a review pipeline. The check
   is a different agent with a clean context, often of another family, and the head decides on its output. 16% of the
   other projects' delegations are checks, and the review stage alone was split into 4–6 independent passes.
3. **Specify or design against implement as separate sessions** when the change is large. The hand-off was a file
   (brief or stream prompt, plan line, checkpoint), and the implement session never needed the conversation.
4. **Orchestrator against implementer across harnesses** worked when the protocol was a file pair with a sentinel and
   the implementer was forbidden contracts, names, math and commits: 16 zones, 13 rework rounds, all ending in green
   gates.

**Where autonomy broke down**
- Consequential choices inside a production stage, caught by a side observer (4) or by the owner (stop messages: 10 +
  15).
- The owner as message bus: brief launches, "report ready", pasted outputs, cross-repository answers (relay 30, prompts
  for other sessions 68, stage launches 16). In the data, only the driven-session pattern took this off the owner, and
  only after an explicit grant.
- Parallel producers in one tree or on the wrong base: collisions, stray staging, a whole fan-out round relaunched.
- Reports against reality: a report not matching the tree, a hand-back lost, a ledger seeded from the wrong prior
  review. Each was caught by the head checking the artefact, never by trusting the report.
- Session economy against stage purity: agents ask for a new session per stage, and the owner compacts and stays.

## Limits

- The owner turns of akmon, alatyr and azvedi were filtered by keywords such as role, session, review and context, so
  their shares are shares of *topical* turns, not of all turns.
- The delegation-kind classifier works on descriptions of at most 120 characters, so it is coarse: on a hand check,
  about 1 in 15 lands in the neighbouring kind.
- "Cross-harness" shell events are mostly false positives, that is commands that merely contain the word `codex` or
  `qwen`; the real launches were counted by hand and from second-opinion artefact names.
- One owner dominates every corpus, and the other projects share one workflow standard, so the corpora are not
  independent samples. Most delegations come from three projects, and cross-family evidence comes from one project.
- Nothing here measures the quality of output, only structure and friction.

## Verdict

**The boundary that matters is "every consequential decision closed", and a stage is closed by a check, not by its
producer.** The owner's time goes to launching and relaying between stages, so a staged design pays only once a head or
a scheduler can start the next stage and take its report back without him.
