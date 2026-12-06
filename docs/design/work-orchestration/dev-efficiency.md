# B7 — development efficiency: cheaper in attention, wall time and tokens

> Block of the [work-orchestration track](README.md) §6 · ergon **A91** · specification
> [dev-efficiency.spec.md](../../specs/work-orchestration/dev-efficiency.spec.md) · decision block
> [ADR 0034/D16](../../adr/0034-work-orchestration.md): every package is adopted, the delegation default
> narrowed and `git stash` denied in favour of a proof that a test fails without the change. This design names
> each package, the rule it changes and where that rule is owned, and the exact text of each change. No rule
> file is edited by it; each package's athlos applies its own change.

## 1. The problem

Development with agents spends three things the work does not need to spend:

- **owner attention:** relaying a prompt from one session to another, asking for status, re-explaining after a
  compaction;
- **wall time:** the full suite and the checks chained many times in one session, a package rebuilt for a
  change that does not touch packaging, a "fails without the change" proof taken by stashing the working tree;
- **tokens:** a subagent started for a short sequential step whose output the session reads anyway, a full
  re-review where only the delta changed, a nested background wait, and a test suite that only grows — a test
  per change and a test per review finding, never consolidated.

The rules that own these costs are the entry file's delegation clause, the guardrail, the pre-commit gate and the
language profiles' test sections. Each package changes the one rule it touches, where that rule is owned, and is
measured on akmon's own sessions before it is relied on (D16).

## 2. Current truth — the delta base

| Fact | Owner | Where |
|---|---|---|
| delegation is the default: every independent mechanical sub-step goes to a subagent | AGENTS.md § Delegation; ADR 0004 decision 2; ADR 0031/D06 | also `hooks/hook_core.json` `delegation_line` and `delegation_nudge_message`, `src/akmon/init.json` (the shipped block), `docs/design/model-routing.md`, `guardrails/_common.md` § Route by task kind |
| a behaviour change ships with a test | stated three times | `pipelines/pre-commit.md` step 1, `profiles/python.md` § Tests, `profiles/js.md` § Tests |
| a test may reach any name; nothing marks a private reach | — | akmon's own suite: about 2,600 test functions under `meta/tests/`, several hundred calls into `_`-prefixed names |
| no tool proves that a test fails without the change | — | an agent stashes or reverts the working tree to show it |
| `git stash` is not a history command to the commit guard: it is neither asked nor denied | `hooks/hook_core.json` `git_history_subcommands` | — |
| the self-check already runs only the legs the change set can affect | `meta/self_ci.py`, `meta/self_ci_legs.json` | AGENTS.md § Verification |
| slow and integration tests are marked so the default run stays fast | `profiles/python.md` § Tests | — |
| data-first argument order | `rules/code.md` § API shape | no checker |
| the always-loaded context is counted and ratcheted | ADR 0033, `common/always_loaded.json` | A49 owns the cleanup of duplicated rules |
| a delegate's report | `rules/unattended.md` § The report; the brief and report contract of B2 | [sessions-and-checkpoints](sessions-and-checkpoints.md) §3.7 |

## 3. The packages

Seven packages stay in this block; three land in other blocks (§5). Each is one athlos after this design (A91.1).

| # | Package | The rule it changes | Owned by | Athlos |
|---|---|---|---|---|
| P0 | measure first | — (evidence) | `meta/MEASUREMENTS.md` rows | A91.2 |
| P1 | the proof tool and the stash denial | "a behaviour change ships with a test" gains *that fails without it*, shown by the tool; `git stash` denied | `guardrails/_common.md` § Commits & ownership; `hooks/hook_core.json` | A91.3 |
| P2 | test rules | a new test only for a new branch or contract; public API; a check is not a test | `rules/code.md` § Tests (new, the one owner) | A91.4 |
| P3 | when to delegate | the default kept; a step below the measured break-even stays in the session; noisy output always out; delta re-review; no nested wait | AGENTS.md § Delegation, with its carriers | A91.5 |
| P4 | the test loop | targeted runs while editing, the full suite once before the commit offer; a suite time budget | `pipelines/pre-commit.md` step 1 | A91.6 |
| P5 | consolidation by coverage overlap | a test is removed only when the coverage it carried stays | a tool and a task kind | A91.7 |
| P6 | the argument-order checker | the mechanical half of `rules/code.md` § API shape | a checker under `[check]` | A91.8 |
| P7 | an external skill catalog | none today; a pinned, licensed, opt-in catalog | its own ADR block, after A55's listing budget | A91.9 |

### P0 — measure first

Nothing below is relied on until akmon's own sessions show the cost it removes. A session digest reads the
recorded sessions — Claude Code transcripts and Codex rollouts, the same roots the learning run reads — and counts
per session: compactions, interrupts, owner messages that relay a prompt or ask for status, test runs and their
wall time, stash and revert commands, delegate calls with their model, duration and nested waits. It writes one
`MEASUREMENTS.md` row per metric with the command that reproduces it, so the same numbers are taken again after
each package lands. **Trade-off:** a heuristic classifier of owner messages miscounts; the row says so, and only a
change in the count is read, never its absolute value.

### P1 — the proof tool and the stash denial

**The tool** (`akmon tool prove <test>…`) checks the base revision out into a temporary worktree, copies the named
test files into it, runs them there and in the working tree, and reports *fails at base, passes with the change*.
It leaves the checkout untouched and refuses, naming the test, when the test passes at base too. **The denial:** the
commit guard denies `git stash` and its writing subcommands for every actor, and its message names the tool;
`stash list` and `stash show` stay allowed. A stash hides uncommitted work in a store every session of the checkout
shares, where another session can pop or drop it; the main checkout is the owner's (AGENTS.md § Commits).
**Order:** the tool lands before the denial, so an agent never loses the only way to show a failure.
**Trade-off:** a test whose fixtures changed with the code cannot run at base; the tool reports that as its own
outcome, and the proof is then argued in the report instead.

### P2 — test rules

One owner for the rule, `rules/code.md`, which every session loads beside the guardrail; `pre-commit.md` keeps the
gate (no commit on red) and links to it, and each language profile keeps only how the rule reads in its language
(the private-reach marker's spelling, the slow marker). The rules follow
[Software Engineering at Google, ch. 12](https://abseil.io/resources/swe-book/html/ch12.html): test through the
public API, test behaviours rather than methods, and keep tests unchanging. **Trade-off:** `rules/code.md` grows by
about 900 bytes in every session's starting context; removing the two duplicated sentences gives back about 200.
The rule binds new and changed tests; existing private reaches are left to P5's consolidation.

### P3 — when to delegate

Delegation stays the default, because a delegate runs on a cheaper tier: the same mechanical work costs several times
less there than on the orchestrator's model. The one exception is a step smaller than a delegate's fixed cost — its
starting context at the worker's price, the brief written at the orchestrator's output price, the report read back at
its input price. A step pays to delegate when its own tokens at the orchestrator's price exceed that fixed cost plus
the same work at the worker's price; one `grep` or a one-line edit stays in the session, a sweep of thirty files or a
test run with a long log goes out. Noisy output goes out even when it is small: whatever the orchestrator reads stays
in its context and is read again on every later turn. Parallel steps and an independent review go out as before —
they pay even at one tier. The threshold is not judged by eye: P0 measures each delegation's tokens at its tier's
price and the delegate's starting context, and A49 lowers the latter, which lowers the threshold. **Relation to
accepted blocks:** ADR 0004 decision 2 and ADR 0031/D06 stay — delegation is the default and every kind has a named
delegate; only the exception "atomic" becomes the measured threshold (D-A91-DELEG-WORDING (d)). **Trade-off:** P0 grows
by a token count per call and the tiers' prices; the nudge needs the threshold to count only steps above it.

**Prices are kept as ratios** (D-A91-PRICE-RATIOS (a)). The threshold compares costs between models, so what it
needs is each model's price relative to a reference model, per kind of token — input, output, cache read, cache
write for five minutes and for an hour, and a long-prompt tier where a vendor has one — not the dollars. Example
from the vendor's list: `opus-5-5 = 1`, `sonnet-5-5 = 0.5`, `haiku-5-5 = 0.025` (0.125 on a prompt over 100,000
tokens). The reference's absolute price is optional and serves only a report in money. Layers, each overriding the
one before: akmon's default, the user's file for all projects, the project's `.akmon.toml`. A model with no row takes
the ratio of its routing tier (worker, mid, reasoner). **Later, not urgent:** ratios across vendors on one scale, so
the routing ([ADR 0034](../../adr/0034-work-orchestration.md), A85, A84) can send a task to another vendor's model
where it is cheaper for the same result; and the probability that a task overruns its estimate, read from the
estimate and the actual tokens per task joined by the task id (ADR 0036/D01). A cheap model that takes long or fails
costs more than its ratio says; speed and the chance of success join the price there.

### P4 — the test loop

While editing, the session runs the tests the change touches; the full suite runs once, before a commit is
offered; a package build runs only when packaging changed — what `meta/self_ci.py` already does for akmon's own
legs, stated for every project. A project may declare a suite time budget in `[test]`, and `verify` warns when the
last full run exceeded it. **Trade-off:** a targeted run misses a test the change breaks elsewhere; the full run
before the commit offer catches it, later.

### P5 — consolidation by coverage overlap

A tool runs the suite with per-test coverage contexts and lists groups of tests that cover the same lines and
branches, proposing each group as one table test. The proposal is a task of its own kind, reviewed like a change:
coverage does not decrease, and no test is deleted silently — each removal names the table row that replaces it.
The count of tests is no longer a ratchet. Piloted on akmon's own suite. **Trade-off:** line overlap is not
behaviour overlap; two tests on the same lines may pin different behaviours, so the tool proposes and never
removes.

### P6 — the argument-order checker

`rules/code.md` § API shape states the order; per its own rule ("a rule a program can check lives in the checker"),
the mechanical half moves into a checker: a pass over the public signatures a change adds, warning where an option
or a spec comes before the data the callable acts on. Exceptions are declared as data with their reason. The prose
keeps what the checker cannot see. **Trade-off:** "data" is judged from names and annotations and is heuristic, so
the check warns and never fails.

### P7 — an external skill catalog

Declared data, one entry per external skill: its source and path, a pinned commit, its license, the harnesses it
serves, a verdict (recommended, allowed, rejected with its reason), its overlap with an akmon skill and any conflict
with akmon's rules. An entry is admitted after an instruction review, a security pass over its scripts and a license
check; the owner decides. A developer opts in locally, a project in `.akmon.toml`; `sync` materializes the pinned
copy and `verify` reports drift. Its descriptions count against the listing budget of A55, so it waits for that.
It is contract-level and gets its own ADR block when it is designed; this design only places it.

## 4. The change list

The exact text each package applies. Text in *old* is replaced by text in *new*.

### 4.1 AGENTS.md § Delegation (P3)

*Old:* "**Delegation is the default:** for every non-trivial task, before the first repository sweep, edit, or test
run, decompose the work and delegate every independent mechanical sub-step to available subagents without waiting
for an owner prompt, keeping only decomposition, routing, synthesis and owner dialogue; skip only when the task is
atomic or the harness exposes no subagents, and state the reason."

*New* (D-A91-DELEG-WORDING (d)): "**Delegation is the default:** for every non-trivial task, before the first
repository sweep, edit, or test run, decompose the work and delegate every independent mechanical sub-step to
available subagents without waiting for an owner prompt — a delegate's tier is cheaper. A step below the break-even
stays in the session: one whose own tokens cost less than a delegate's start, brief and report (the threshold is
measured, [MEASUREMENTS](../../../meta/MEASUREMENTS.md)). Noisy output — a wide search, a log, a failing run — always
goes out, since what the session reads stays in its context. A re-review covers only what changed since the last one,
and no delegate waits behind another background wait. The session keeps decomposition, routing, synthesis and owner
dialogue; skip only when the harness exposes no subagents, and state the reason."

The rest of the clause (the work style) is unchanged. **Carriers changed with it,** so they cannot drift:
`hooks/hook_core.json` `delegation_line` and `delegation_nudge_message`; `src/akmon/init.json` (the block shipped
to a consumer's entry file); `guardrails/_common.md` § Route by task kind, first bullet ("route by task kind" stays,
"every delegable kind has a named delegate" stays, the trigger is the clause's); `MODEL.md` § Capability tiers;
`docs/design/model-routing.md`; the conformance fixtures and `meta/self_ci.py`, which match the old sentence.
ADR 0004 decision 2 and ADR 0031/D06 get an amendment line pointing to the new block.

### 4.2 guardrails/_common.md § Commits & ownership (P1)

*New bullet*, after "No AI `Co-Authored-By` trailer":

"- **Never `git stash`.** A stash hides uncommitted work in a store every session of the checkout shares, where
  another session can pop or drop it. To show that a test fails without the change, run `akmon tool prove`, which
  runs it against the base in a temporary worktree and leaves the checkout untouched."

*Runtime check line* after the section's existing one: "Runtime check: git.no-stash — whole, every actor
(`stash list` and `stash show` allowed); detail in `[hooks/README.md](../hooks/README.md)`." The guard reads a new
`git_denied_subcommands` list in `hooks/hook_core.json`, so the verbs are data.

### 4.3 The test rules (P2, P4)

*New section* in `rules/code.md`, after § Don't duplicate what the code already states (the quoted links below are
written from the file that receives them, so they are shown as code here):

"## Tests

- **A behaviour change ships with a test that fails without it.** Show the failure against the base with
  `akmon tool prove`, never by stashing or reverting the working tree.
- **A new test only for a new branch or a new contract.** A case a test already covers is a new row in that test's
  table; a review finding becomes a test only when it names an uncovered branch.
- **Tests use the public API and assert behaviour, not calls.** A test that reaches a private name carries the
  language's private-reach marker with its reason.
- **A check is not a test.** A rule about the text of the code — a link, an import, a marker — lives in the
  project's checker.
- **A test is never deleted to get green;** a consolidation removes one only when the coverage it carried stays."

`pipelines/pre-commit.md` step 1, *old:* "A behaviour change must come with a test that covers it." *New:* "While
editing, run the tests the change touches; run the full suite once, before the commit is offered. A behaviour change
comes with a test under `[rules/code.md § Tests](../rules/code.md#tests)`."

`profiles/python.md` § Tests, *old:* "**A behaviour change ships with a test.** Tests mirror the source layout."
*New:* "**Tests mirror the source layout;** the test rules are `[rules/code.md § Tests](../rules/code.md#tests)`. A
private reach is marked `# private-reach: <reason>` on its line."

`profiles/js.md` § Tests, *old:* "**A behaviour change ships with a test.** Tests sit beside the source or mirror its
layout, as the project already does." *New:* "**Tests sit beside the source or mirror its layout,** as the project
already does; the test rules are `[rules/code.md § Tests](../rules/code.md#tests)`. A private reach is marked
`// private-reach: <reason>` on its line."

## 5. What lands elsewhere

| Package | Where |
|---|---|
| the session's lifecycle: a checkpoint before compaction, a short resume brief, a hand-over instead of the owner relaying a prompt | B2, [sessions-and-checkpoints](sessions-and-checkpoints.md) (A86) |
| a long-lived orchestrator over zone sessions, every finding routed, the stage prompt checked against the package's conventions | B2 (the brief and report) and B4 (`finding.route`) |
| a starting context without duplicated rules | A49 |
| a delegate's report contract | B2's report; `rules/unattended.md` § The report |

## 6. Order

P0 first: it is the baseline every other package is judged by. Then P1 (the tool, then the denial) and P2 together,
since the new test rule names the tool; then P3, once P0's delegate counts are in; then P4; then P5, piloted on
akmon's suite; then P6; P7 last, after A55. P0 is measured again after P1–P3 land and again after P5.

## 7. Decisions taken

| Code | The owner's answer | Where |
|---|---|---|
| **D-A91-ADOPT** | (b) every package, the delegation default narrowed and `git stash` denied in favour of a proof | ADR 0034/D16 |
| **D-A91-TEST-OWNER** | (a) `rules/code.md` § Tests owns the test rules; the pre-commit gate and the profiles link to it | §4 |
| **D-A91-STASH-SCOPE** | (a) a guardrail: every actor on every project | §4 |
| **D-A91-DIGEST-HOME** | (a) a verb of the learning run's session reader | P0 |
| **D-A91-PRICES** | (a) the digest keeps a price table, checked against the vendor's published list | P0 |
| **D-A91-PRICE-RATIOS** | (a) prices as ratios to a reference model per kind of token, layered default → user → project, a missing model by its tier; ratios across vendors later | P3 |
| **D-A91-DELEG-WORDING** | (d) delegation stays the default; a step below the measured break-even stays in the session; noisy output always goes out — the reason to narrow is the delegate's fixed cost, not the kind of step | P3, §4.1 |

## 8. Open

None.

## 9. Resume point

**Written:** this design and its [specification](../../specs/work-orchestration/dev-efficiency.spec.md), reviewed and accepted by the owner, every
question answered. **Built:** nothing. Next: A91.2 (P0) runs first.
