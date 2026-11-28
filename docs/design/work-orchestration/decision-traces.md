# B4 — Decision traces: the decision kept where it was made, and learnt from again

> Part of the [decision module](decision-module.md) (ergon **A88**) · extends its §4 (the contract) and §7 (the
> review cycle, the labeller) · decisions: [ADR 0034](../../adr/0034-work-orchestration.md) D04, D11, D13.
> **Stage: design, decided.** No specification yet; the decisions are §13.

## 1. The problem

The owner's words, condensed: *every stage that decides something — accepting a work item, reviewing a change,
any other — records its decision with the means of the platform where the decision is made. Later, from the
history of decisions and what came of them, a reverse analysis says where we were wrong and why, where we were
right on the merits and where we only guessed, and turns that into the material to learn from. This works on
finished work too: closed items, reviewed changes and how their authors resolved the review.*

Four demands follow:

- **The record lives at the artifact**, not only in the module's local journal: anyone with access to the
  artifact can re-read it, and a lost or foreign checkout loses nothing.
- **Supervision is part of the decision**: a decider proposes, a supervisor (a person now, an agent later)
  confirms or overrides before the decision is applied, and both answers stay on record.
- **The record survives a change of the decision logic**: it names points by meaning and version, never by a
  host's local codes that a redesign renumbers.
- **The analysis can be redone**: by a later model, a later reviewer, on the same records.

## 2. Current truth — the delta base

| Fact | Where | What this design adds |
|---|---|---|
| one journal line per ask, the state's hash, every decider's answer | `doxa`, decision module §6.4 | the same facts published at the artifact as a **trace** (§3); the journal becomes rebuildable from traces (§8) |
| an outcome joins its ask by `ask_id`; sources `owner` > `verifier` > `gate` > `delegate` | §4.3, §7.1 | an inferred-outcome source kept apart (§6); the supervisor's answer as a label (§5) |
| a labeller outside the module finds late outcomes through `artifact` | §7.1 | outcome rules declared per point by the host; history replay for items decided before traces existed (§9) |
| the review cycle scores deciders on a holdout | §7 | the **retrospective**: each decision classed as justified, lucky or wrong with a cause (§7) |
| a point has an id; no version | §6.1 | a point version with a migration rule (§4) |

## 3. The trace

A **trace** is one decision moment written where the decision is made: a comment on a work item in a tracker,
a review comment on a change request in a forge, a line in a local file where no platform exists (a session
prompt). Its record is a `metis.decision`. The host writes it; the module owns its format, its formatter and its
parser, so every host reads every other host's traces the same way.

A trace has two parts, the way a knowledge note carries machine metadata beside its prose:

- **the human part**, rendered from the machine part by the module's formatter — short, in the host's words,
  readable without the machine part;
- **the machine part**, one JSON object in a fenced block closing the comment, `"schema": "metis.decision"`. The
  parser reads only this block; the human part may be reworded by a later formatter without changing a fact.
  The block sits inside the platform's collapsed section — a `<details>` block in a markdown forge, an expand
  macro in a tracker — so a reader sees the human part first; the parser finds the block by its `schema`,
  whatever wraps it.

```json
{
  "schema": "metis.decision",
  "point_set": {"name": "intake", "version": "2.1"},
  "stage": "intake", "round": 1, "mode": "live",
  "ask_id": "a-7f3c2e", "artifact": "tracker:ITEM-41", "state_hash": "sha256:ab12…",
  "points": [
    {"point": "intake.decided", "version": "1.0", "subject": null,
     "answer": "yes", "confidence": 0.91, "answered_by": {"model": "decider:flash", "params": "v3"},
     "supervisor": {"kind": "person", "answer": "no", "reason": "the choice of model is still open"},
     "applied": "no"},
    {"point": "intake.repo_match", "version": "1.0", "subject": "pricing-service",
     "answer": "yes", "confidence": 0.84, "answered_by": {"model": "decider:flash", "params": "v3"},
     "supervisor": null, "applied": "yes"}
  ],
  "verdict": {"value": "needs-person", "by": "supervisor"}
}
```

- **Points by meaning, never by a host's codes.** A host's decision logic may number its steps (a tree's node
  `C4`); the trace names the point (`intake.decided`). The formatter may show the host's label; the parser never
  depends on it.
- **`subject`** names what a per-candidate point was asked about, by a key that survives the next round: a
  repository's name, a review finding's fingerprint (the hash of its file, its anchor and its normalised text) —
  never its number, since a review numbers its findings anew each round; the number shown to readers is
  `subject_label`. `null` for a point asked once per artifact.
- **`point_set`** is the host's set of points and its version (the decision logic as a whole); **`version`** is
  the point's own (§4). **`verdict`** is the stage's decision as a whole and who settled it.
- **`confidence`** is written only when the host's configuration allows it for that platform: an internal tracker
  may show it, a forge others read may not. The review never needs a published confidence — it re-asks (§7).
- **`mode`**: `live` (the decision was applied) or `replay` (written afterwards for an item decided before traces
  existed, §9).
- **`shadow: true`** on a point observed, not applied: its decider answered, the host applied its incumbent (a rule,
  a person), and `applied` is what was applied. The retrospective scores a shadow point's `answer` against the
  outcome, never its `applied`, so a decision the decider did not make is never charged to it.
- **`answered_by`** names what actually answered. When the decider was unavailable and the point's rule answered
  for it, `answered_by` is the rule and `fallback` says which decider was down and why
  (`"decider:flash unavailable: timeout"`), so an outage is never read as the model's error (§7, cause
  `unavailable`).
- **What is published.** The state text never: only its hash. The supervisor's reason is masked by the formatter
  before it is written — secrets, tokens, e-mail addresses, home paths. No person's name is in the machine part:
  the platform shows who wrote the comment, and `kind` is enough to rank the label.
- **One trace per artifact, stage and round, written once.** What was decided at the time is never edited. A
  later supervision or correction is its own record beside it (§5); a new round (a second review of the same
  change) writes a new trace, so the history of rounds stays readable.

## 4. Versions and migration

A point carries a version `major.minor`; the set of points carries its own.

- **Minor** — the wording, the criteria or the threshold changed, the question did not: labels of every minor of
  one major are comparable and join the same material.
- **Major** — the question's meaning changed: a label of an older major does not count for the new one. The point
  may declare a **migration** — old id and value → new id and value — and only migrated labels carry over; the
  rest stay in the older major's history, still read by the retrospective.
- **A renamed or split point** is a major change of the set, declared the same way.

A trace is parsed against the versions it names, so a host's redesign never breaks the reading of old traces.

**Record names and their change.** A record's kind is two words: whose it is and what it is. A record every
deciding host shares carries the module's name — `metis.decision`, `metis.supervision`, `metis.retrospective`,
`metis.outcome`, `metis.artifact` — and the host that wrote it is the `stage` field; a host's own record carries
the host's name (`intake.<what>`). A kind has no number: it changes by addition only — a reader ignores a field it
does not know, a field whose meaning changes takes a new name, and a change no reader could follow is a new kind.
Point versions keep their numbers: they are compared, major against major, never converted.

**Compatibility across implementations.** The record shapes are the contract, published as JSON Schema files with
round-trip fixtures. Another implementation in another codebase keeps its own module name and still learns from
the same artifacts: when its records carry these kinds and fields under its own prefix, a converter swaps the
prefix and nothing else.

## 5. Supervision

The decider proposes; before the decision is applied a **supervisor** verifies it: agrees, or changes the answer
and gives a short reason. The host decides where the supervisor sees the proposal (its own preview of the run).

- The trace keeps **both answers** — the decider's and the supervisor's — and the `applied` one. The short reason
  goes in the trace; the full reasoning stays local, in `doxa`.
- A person's answer is an `owner` label. An **agent supervisor** — a later, automatic one, asked only where the
  point's policy says (a low confidence, a high stake) — writes `delegate`: evidence, never a promoter, until a
  person confirms it (§7.1 of the module design).
- A disagreement between decider and supervisor is the most valuable case the module can get: the retrospective
  lists it first.
- No supervisor took part: `supervisor` is `null`, and the decision teaches only through its outcome (§6).
- **A late supervision** — after the decision was applied, or on a finished item — is a **supervision record**
  (`metis.supervision`, the same two-part shape) beside the trace, joined by `ask_id`: per point the
  supervisor's kind, answer and short reason. The trace stays as written; a supervision record from a stronger
  source replaces a weaker one in the material, never in the artifact (§7.1 of the module design).

## 6. Stages and outcomes

**Each stage writes its trace on the artifact its decision concerns.** A change request's review round writes on
the change request: one work item may have several changes and several rounds. The summary on which the work
item's state changes — done, returned, accepted — is a trace on the work item. A stage that changes nothing on a
platform writes locally.

**A session is an artifact too, a local one.** A point asked over a person's turn in an agent session (which route
serves the request, which skill fires) writes its trace to a local file and never publishes it. Only a turn the
person typed is a decision moment: text the harness injects into the same channel — an agent's hand-back, a
background task's notification, a command's output — writes no trace, else the material learns from what nobody
asked. The outcome is the person's next move: the route they took instead, a correction of the one chosen.

**An outcome** is what came of the decision, read later from the artifacts by a host labeller (§7.1): a
review finding fixed, disputed or ignored and how the author resolved the thread; a work item closed with a merged
change, closed without one, reopened, returned with a question. The host declares, per point, which outcome
rules it trusts:

- a check that tests the answer itself (a test run, a backtest) is a `verifier` and may promote, as today;
- **an inference from what happened later** (closed without a change ⇒ it was not implementation work) is a new
  source, `outcome:<rule>`: kept apart, measured on its own, never a promoter — an outcome is not proof that the
  decision was right or wrong.

## 7. The retrospective — right on the merits, lucky, or wrong

`metis retro [<point>]` joins traces, supervisions and outcomes, and classes every decision with a known outcome:

| Class | When |
|---|---|
| **justified** | the answer matches the outcome, its confidence is far from the threshold, it holds when the question is reworded, and the reason the point gave matches the reason of the outcome |
| **lucky** | the answer matches, but the confidence sat near the threshold, or a rewording flips it, or the outcome happened for another reason |
| **wrong**, with a cause | `state` — the text lacked what was needed; `question` — the question or its criteria misled; `threshold` — the cut-off was off; `model` — the decider failed on a good text; `unavailable` — the decider was down and the rule answered for it (`fallback` in the trace); `outcome-noise` — the outcome says nothing about the decision |

The industry measures the same three things: closeness to the threshold and calibration; consistency of answers
over reworded inputs (self-consistency, Wang et al., 2022); and "right for the wrong reasons" as its own class of
error (Ross, Hughes and Doshi-Velez, 2017). Rewording costs extra asks, spent only in the retrospective.

Each cause points at its repair: `question` → the wording, `threshold` → calibration, `state` → what the host
puts in the case, `model` → another decider, `unavailable` → the route's availability, not the point.

**The retrospective is itself a record.** An agent drafts the class and cause, reading the artifact, the change
and its review; a person confirms. Its conclusion is a separate **retro record** (`metis.retrospective`, same two-part
shape) on the artifact: the gist of what went wrong or right *for that version* of the point and the decider, and
who analysed it (a person, or a model and its version). A later model may analyse again: it adds its own retro
record and reads the earlier ones as input, never overwriting them. The full analysis stays local; the published
gist is enough to analyse again when the local copy is gone.

## 8. Harvest — the journal rebuilt from the artifacts

`metis harvest [<point>] [--since]` reads traces, supervision records, retro records and outcomes from the
artifacts and rebuilds the
journal, the outcomes and the labelled cases in `doxa`, which becomes a **cache**: deleted, it is rebuilt.

- **The module knows no platform.** A host gives a **reader** through the `process` adapter: it lists the
  artifacts with traces and returns their comments and outcome facts as `metis.artifact` lines; the module
  parses the traces and joins them. A cursor keeps where the last harvest stopped.
- **The case text stays the host's** (§8.2 of the module design: no host code in the module). A harvested label
  carries the `state_hash`; the host rebuilds the case for that point, and a case whose rebuilt hash differs is
  kept out of promotion and listed.
- **The text as of the decision.** Where the platform keeps an artifact's history, the host rebuilds the state at
  the decision moment; without it, the current text is used and the case is marked `final-text` (§9).

## 9. Replay on finished work

Items decided before traces existed — closed work items, changes reviewed long ago — are learnt from by
**replay**: the current deciders answer on the artifact's state as of the decision moment, the outcome is read as
for a live trace, and the trace is written with `mode: replay`.

- **Leakage.** A closed item's final text often carries the solution written in during the work; a decider that
  reads it "predicts" what it was told. The state is rebuilt as of the moment work started, from the platform's
  history; a case with only the final text is marked `final-text` and never calibrates a threshold.
- **No new state is set on a finished item**: a replay writes its trace (and the supervisor's labels and the retro
  record, when given) and nothing else.
- **Review rounds already carry decisions and outcomes** — a review's findings, the next round's verdict on them,
  the author's replies and whether the flagged lines changed — so a forge's history yields live traces in
  substance, without replay; it is the quickest source of real material.
- **Batches.** Replay runs in small batches a supervisor goes through together with the agent, so the format and
  the rules are tested on few items before many.

## 10. The material — filters

Every labelled case carries in its metadata: the source (`owner`, `verifier`, `outcome:<rule>`, `delegate`), the
mode (`live`, `replay`), `final-text` when it applies, the point's version, the stage, the labeller, the time it
was labelled, and whether it is newer than the point's last applied parameters version.

- **Promotion and thresholds use only `owner` and `verifier` labels** on cases that are not `final-text`.
- **A temporal holdout**: fitted on decisions before the last applied parameters version, scored on the ones
  after — the date of the last training is the split, not a filter on the side.
- **One case per artifact and point in the holdout**, the latest labelled: several asks of one task are not
  independent cases, and counted apart they make a test of a change too sure ([decision-module](decision-module.md)
  §7.2).
- **Retraining is proposed** when the new labelled cases since the last version pass the point's threshold, or the
  error on them rises (§7, step 4 of the module design).

## 11. Where each record lives — summary

| Record | Where | Written by | Rebuildable |
|---|---|---|---|
| trace — `metis.decision` (decision, supervision, short reason) | at the artifact of the stage | the host, once, at the decision | — it is the source |
| supervision record (a late supervision) | at the artifact, beside the trace | the host, for the supervisor | — |
| outcome facts | the platform's own state (status, merged change, review threads) | nobody; read | — |
| retro record (the gist per version) | at the artifact, beside the trace | the retrospective, confirmed by a person | — |
| full reasoning, full analysis | `doxa` | the host, the retrospective | no — local, richer |
| journal, outcomes, cases | `doxa` | `metis harvest` | yes |
| accepted cases, parameters versions | `episteme` | the review cycle | from `doxa` |

**Many hosts, one shape.** The module serves its first host and any later one the same way:

- **A point is known by its set and its id** (`point_set.name` + `point`), so two hosts' points of one name never mix in
  a harvest or a shared material.
- **Publishing is the host's switch**, per point and per platform, in its configuration: off, the trace stays
  local; on, it goes to the artifact. A host that adopts the module starts with it off.
- **Each host reads and writes with its own credentials** on its own platforms; the module holds none.
- **Material leaves a host only masked**: shared cases carry the text, the label, the labeller's kind and the
  date — no session, no author, nothing a masking check refuses.

## 12. Grounds for the load-bearing choices

**The record at the artifact.** It is the only place every developer reaches, and the outcome lives beside it.
*Rejected:* a shared database of decisions — a new service to run and a second copy that drifts from the artifact.

**A JSON block closing a readable comment.** Readers keep a comment they can read; the parser keeps facts that a
reworded prose cannot change; the platform's collapsed section keeps the block out of a reader's way.
*Rejected:* parseable prose lines — every wording change becomes a format change; hidden markup — not every
platform keeps it; an open block — every review comment ends in a screen of JSON.

**A subject by a stable key.** A review renumbers its findings each round, and the outcome of a finding arrives in
the next one; only a key built from the finding itself joins them. *Rejected:* the round's number with a mapping
kept by the reader.

**A shadow point and a fallback said in the trace.** The retrospective charges a decision to the decider that made
it; an applied rule's answer, or an outage, charged to the model would teach it from what it never said.

**Points by meaning and version.** A host's codes are renumbered by a redesign; meaning and version let a label
cross minor changes and stop at a major one. *Rejected:* host codes with a mapping table kept by each host.

**Inferred outcomes kept apart.** An outcome tells what happened, not whether the decision was right; mixing it
with a person's labels would teach the threshold from noise.

**Record kinds in two words, no number.** A name that says whose a record is and what it is reads without a table,
and a module prefix leaves the host in a field, so a new host needs no new parser. Growing by addition is how
long-lived message formats stay readable (the field rules of Protocol Buffers; CloudEvents gives a breaking change
a new `type`). *Rejected:* a version number in the kind — every converter must map numbers; the host's name as the
prefix of a shared record — the harvest and the converter would have to know every host. Fields are named by what
they mean (`answered_by`, `applied`, `reason`, `artifact`, `point_set`, `verdict`), one name across ask, answer
and record.

## 13. Decisions taken

| Code | The owner's answer | Where |
|---|---|---|
| **D-DM-RETRO-CLASS** | (a) *lucky* by three tests: confidence in the lowest fifth, a flip under any of 3 rewordings, a reason mismatch judged by a person | §7 |
| **D-DM-REPLAY-TEXT** | (a) a replay reads the state at the start of work from the platform's history; without it the case is `final-text` and never calibrates | §8, §9 |
| **D-DM-OUTCOME-SOURCE** | (a) `outcome:<rule>` ranks below `verifier` and above `delegate`, and never promotes | §6, §10 |
| **D-DM-TRACE-EDIT** | (b) a late supervision is a separate supervision record; the trace is never edited | §3, §5 |

**Also decided by the owner, in this design's dialogue:** points by meaning with versions and a JSON block, formatted
for people (§3, §4); the retrospective as its own record beside the trace, re-analysable by a later model (§7);
a trace per stage on that stage's artifact, the summary that changes a work item's state on the work item (§6);
inferred outcomes apart from a person's labels (§6, §10); supervision before apply, both answers on record, the
short reason published and the full one local, an agent supervisor later (§5); replay in small batches, starting
with recently finished items (§9); the design homed here, a host implementation following it. Added after
review, accepted by the owner: a shadow point and a fallback in the trace, and the cause `unavailable` (§3, §7); a
subject by a key stable across rounds (§3); the block in a collapsed section (§3, §12); what is published and what
is masked (§3); compatibility across implementations by schema files and fixtures, a converter swapping the
module prefix (§4); a session's decision moment is a person's turn only (§6); many hosts — points by set and id,
publishing off until a host turns it on, masked shared material (§11); record kinds in two words — the module's
name for a shared record, the host's for its own — changed by addition only, no number; fields named by meaning,
one name across ask, answer and record (§4, §12; the module's contract, decision module §4).

## 14. Resume point

**Written:** this design; every choice decided (§13). **Built:** nothing. **Next:** requirements in the module's
specification (a trace round-trip through the formatter and parser, a major version stopping a label, a
supervision record joining its trace, a harvest rebuilding `doxa`, a retro record added beside an earlier one, a
shadow point's answer scored instead of its `applied`, an unknown field ignored and an unknown kind refused, a
finding's subject joining across two rounds, an injected session turn writing no trace, a trace found inside each
platform's collapsed section).
