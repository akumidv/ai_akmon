# B1 — Parallel lines: several heads under one orchestrator

> Part of block B1 of the [work-orchestration track](README.md) · ergon **A85**, tried in A83.4 · beside
> [launch-and-routing](launch-and-routing.md) §3.5, §3.6. **Status: draft on trial.** The developer asked for this
> model to be described and tried; its decisions go to ADR 0034 after the first wave, with what the wave showed.

## 1. The problem

One head with one dependent session does one task at a time. The developer has several tasks whose files do not
overlap, several live sessions, and more than one provider. What is missing is the level above the head: who divides
the work into lines, shares out what is scarce, and brings the results and the questions together.

## 2. The roles

A role is a place in the work, not a harness. Any enrolled session, of any harness and model, may take any of them;
the subagents of a harness may take the last two.

| Role | Does | Lives |
|---|---|---|
| **orchestrator** | divides tasks into lines, shares out slots, checks each line's report, gathers the questions to the developer into one list, prints the carries | as long as the plan |
| **head of a line** | leads **one task**: writes the briefs, checks the work by its own runs, returns or accepts it, commits on the job branch, reports | one task, then it is closed |
| **implementer** | carries out a brief in the head's worktree | a series of tasks; its context is cared for (§3.6 of launch-and-routing) |
| **reader** | checks a result without seeing the author's opinion | one question |

- **What a role needs from a model.** The orchestrator and the head judge, so they take a strong model. The
  implementer writes from a decided brief, so it may be cheaper and faster. The reader differs from the author in
  model. The pairing is a choice of one run and is written in its plan, never in the rule.
- **A line may have no implementer** (design work), and with one line there is no orchestrator: the head is enough.
- **A head is closed after its task is carried.** Its conversation holds one task, and what the next one needs is in
  the files. The next task gets a new head. Whoever started a session closes it: the orchestrator one it opened, the
  developer one of theirs.

The first run: orchestrator and heads on Claude Code, implementers on Qwen Code.

## 3. The schemes and how one is chosen

| Scheme | Fits | Cost |
|---|---|---|
| **in the session** | an atomic task | none |
| **subagents** | short bounded steps, searches | a cold start each; the developer hardly sees them |
| **dependent session** | one task in portions, or another provider, or the developer wants to watch | one session to look after |
| **parallel lines** | two tasks or more whose paths do not overlap, each longer than a portion | a head for each line; one hand-over more, so detail can be lost |
| **the developer's stages** | the developer moves the stages (the controlling style, ADR 0031/D02) | the developer's time |

A scheme says who does the work. The work style says who may start it, so a scheme never widens what the style permits.

**When it is chosen:**

1. The developer names it, in any words: "in parallel", "through these sessions", "hand it to Qwen". It is taken, and
   the reply says in one line which scheme was understood.
2. The developer does not name it, and the work has two independent tasks or a task longer than a portion. The agent
   proposes one scheme in the plan, with its reason and the cheaper one beside it.
3. Otherwise the agent takes the cheapest that fits and says nothing.

The facts come from code: free peers, overlapping paths, slots. The judgement is the agent's. A session is started or
enrolled only as the style permits. The rule is carried by the delegation text (§7).

## 4. Dividing the work

- One line holds the tasks that change the same files; they run one after another.
- Tasks in different lines have disjoint paths. The files that every task touches — the changelog, the backlog, the
  tools' index — are merged at the carry.
- A **wave** is one task from each line. The orchestrator plans the next wave after the reports of this one, since they
  change the order.

## 5. What is scarce

| Resource | Rule | Ground |
|---|---|---|
| calls to one model endpoint | a limit for each endpoint; the start: four at once, two implementers with one subagent each | on one Qwen endpoint the total speed was 148, 258, 435 and 493 tokens a second for 1, 2, 4 and 6 calls at once |
| the machine | one full test run or full self-check at a time, behind a lock | two at once do not fit in memory beside the sessions |
| the limit of the strong model | fewer heads before fewer implementers; near the limit no new line starts | a line without a head finishes code nobody can accept |
| the developer's attention | one list of questions, from the orchestrator | three sessions that ask separately stop three lines |

## 6. Messages and results

Everything is in files, as in §3.5 of launch-and-routing: a brief, an acknowledgement, a report, on both levels. The
orchestrator reads a head's report and never the implementer's. It does not repeat the head's whole check: it runs the
gates on the branch and samples what the report is unsure of.

A head writes its questions into its report and goes on with what does not depend on them. The developer may write in
any session; the head carries that word up in the line `From the developer:`.

Each line keeps a journal of where the mechanism stopped or misled it. The journals decide what changes in `route`.

**What the code does not do yet:** an assignment does not record who sent it, and a peer can be given a second one
(C262); limits are kept by the briefs alone (C263); a stop at a question is not seen by `route wait` (C260); there is no
view of all sessions (C225).

## 7. Decided and open

- **D-PAR-INTEGRATION** (a), **D-PAR-CLEAN** (a) — [ADR 0029/D14](../../adr/0029-ergon-athlos-step-one-method-of-work.md#d14--a-task-has-a-work-branch-and-agents-gather-beside-it):
  a work branch that only the developer brings commits into, an integration branch where reviewed tasks gather, and a
  carried worktree that the agent removes. The guardrail and code-flow still state D09 alone; they change after C257.
- **D-PAR-TRIGGER** (a) — the text of the delegation rule makes the agent propose a scheme, and a command gives the
  facts. A hook on the prompt is added only if the rule is measured to miss. The task is C264.

Open: the model itself goes to ADR 0034 after the first wave.
