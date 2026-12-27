# B5 — The specification: its lifecycle, its notation and its check

> Block of the [work-orchestration track](README.md) · ergon **A89** · specification
> [spec-notation.spec.md](../../specs/work-orchestration/spec-notation.spec.md) · decision: [ADR 0023/D08](../../adr/0023-project-documents-layout.md)
> (a specification in `docs/specs/`, in OpenSpec's semantics, checked) and [ADR 0034/D17](../../adr/0034-work-orchestration.md)
> (its carriers and its scale). The method is akmon's shipped
> method, debugged on akmon first: everything here holds for every project akmon attaches to.

## 1. The problem

Each design of this track has a specification: what must hold when it lands, each scenario naming its test. The
notation is used in every block, but nothing checks it, and five links around it were never designed:

1. an athlos's steps were copied from the scenarios by hand, so the text lives twice and has already drifted
   (a scenario of A88.1 was cut short in its step);
2. a stage's brief may restate its accept-when in its own words instead of naming the scenarios;
3. the state "green or not" sits in three places — a file-wide header, a per-line marker the check was to
   read, and the athlos's checkboxes;
4. nothing says what happens when a block lands — OpenSpec's *archive*: the delta markers, the design's
   current truth, the documentation;
5. there is no **REMOVED** marker.

And the practice around a specification — explore, specify, review, implement, verify, turn it into
documentation, merge — is not written as one cycle, nor scaled: a one-line fix and a new subsystem would go
through the same motions.

## 2. Current truth — the delta base

| Fact | Owner | Where |
|---|---|---|
| the notation: `R<n>` with one SHALL sentence and a delta marker, scenarios `R<n>.<m>` in GIVEN / WHEN / THEN, each naming its test | ADR 0023/D08 | every `*.spec.md` in `docs/design/`, moving to `docs/specs/` (§4.1) |
| OpenSpec's semantics (delta → archive-merge → dependency invalidation) without its folders and without its tool | ADR 0010 §4 | — |
| an experiment leaves its results in the tree and its materials in its ergon | ADR 0023/D07 | `meta/experiments/` |
| the design-flow, code-flow and review-flow pipelines; the architect, engineer and review roles | `pipelines/`, `roles/` | — |
| the brief and the report | ADR 0034/D14, [sessions-and-checkpoints](sessions-and-checkpoints.md) §3.7 | — |
| a plan holds structure, never state; an athlos's steps are checkboxes | ADR 0029/D08 | `tools/park/` |

## 3. The lifecycle — the practice, in akmon's carriers

The owner's practice with OpenSpec, step by step, and where each step lives here:

| # | Stage | The practice | In akmon | Role | Leaves |
|---|---|---|---|---|---|
| 0 | **explore** | research in "spec mode": rough checks of ideas, discussion | the hypothesis stage — block B8, *peira* ([peira](peira.md)): a hypothesis with its bar written before the first measurement, a probe, a verdict kept even when it is "no" | architect | a verdict; a kept hypothesis becomes a requirement |
| 1 | **specify** | the spec as a design, its goals and a worked-out test coverage | design-flow 1–7: `<subject>.md` and `<subject>.spec.md`, every requirement with scenarios and their tests; the acceptance condition at the coarsest scale (the trunk) | architect | spec `Stage: proposed` |
| 2 | **review** | checked by yourself and by agents | review-flow over the spec: the check (§7), a second opinion from another model family (ADR 0024), the audit pass; the owner accepts the ADR blocks (design-flow 8) | review, owner | spec `Stage: accepted` |
| 3 | **implement** | an agent implements what is written | an athlos per tag; its steps are scenario ids (§5); the brief's accept-when is that list; a choice outside the spec stops the stage | engineer | commits in the job worktree |
| 4 | **verify** | checked by yourself and by agents; benchmarks | the named tests pass; review-flow against the spec; a `live` scenario is a measurement row `M<n>` | review | the report against the ids |
| 5 | **land** | the spec turns into an ADR and documentation; the change's delta becomes the main specification before the merge request | §6: per athlos, the last own commit of its job branch, after its review and fixes (§6.1) — the athlos's markers resolved, its delta merged, the design's current truth and the user's documentation following | architect | the athlos's requirements landed; spec `Stage: landed` when no marker is left |
| 6 | **merge** | the merge request; its review reads the change against the target | the owner's squash into their branch (ADR 0029/D09), or an autonomous run's pull request — only after stage 5 (§6.1); the review reads the three texts (§6.2) | owner | — |

**One difference from the practice, kept on purpose:** in akmon the ADR comes at stage 2, before the code — a
consequential choice is the owner's before it is built (the common guardrail). Stage 5 therefore turns the
specification into **documentation**, not into an ADR; an ADR block changes at landing only when building it
showed the block wrong, and then as a new decision request, never a silent edit.

**The loop is a scientist's** — the owner's words: a hypothesis, then its check, again and again. It runs at two
scales: stage 0 tests a hypothesis about the world cheaply, before a design depends on it; stages 1–4 test the
hypothesis that the built system satisfies its requirements, each scenario a check. The decision module runs the
same passage at run time — from *doxa* to *episteme* (ADR 0008, the metis amendment).

### 3.1 Scale — which stages a change takes

Not every change takes every stage. The first row whose signal holds decides, read from the top:

| Scale | Signal (any one) | Stages | What is written |
|---|---|---|---|
| **uncertain** | the design rests on an assumption not yet checked whose failure would change it — a performance bar, a library's behaviour, a model's ability, a user's need | 0 first, then by size | a hypothesis in peira (B8); then as below |
| **large** | several athloses or blocks; a new public contract — a tool, a file format, a schema, a CLI verb; a rule that binds other work; more than one owner decision | 1–6 | an ergon, a design, a specification, ADR blocks |
| **medium** | new behaviour inside one block, one athlos; at most one owner decision, put as a decision request | 1 (short), 3–6 | requirements **ADDED**, **MODIFIED** or **REMOVED** against the block's existing specification — in the file itself until it lands, in a delta file once it has (§4.2) — no new design file when the delta fits in a requirement's sentence; an athlos in the block's ergon |
| **small** | a fix or a change inside existing behaviour; no new contract; no owner decision | 3, 4, 6 | a task row and the test that fails before the change (the code-flow rule); no specification |

A change that grows past its scale while it is built stops and is re-scaled — the same rule as a choice outside
the spec. The **new project** and the **project akmon attaches to** differ only in where stages 0 and 1 are kept
before the code has a home — block B8 and the lemnos ([peira](peira.md) §4–§5).

## 4. The notation

ADR 0023/D08, with these lines fixed so a program can read them:

- **Header:** `> **Stage: proposed | accepted | landed.** Design: <link>.` The stage is a decision about the
  whole document — proposed by the architect, accepted with its ADR blocks by the owner, landed at §6 — and it
  is the only state the file holds (§5.2).
- **Requirement:** `### R<n>-<name> — <title> · <marker> · <athloses>`, as in `### R14-keeps-ground — A landed
  requirement keeps its ground · ADDED (D-A89-LAND-GROUND (a)) · A89.4`. `<name>` is 2–4 lowercase words joined
  by `-`, the first starting with a letter, unique within the specification (§4.3, D-A89-REQ-ID (a)); the number
  is what tools match, the name is checked wherever it is written. The marker is `ADDED` — or `ADDED (<its ground>)`,
  naming the decision it comes from — `MODIFIED (<the
  statement it replaces, with its owner>)` or **`REMOVED (<the statement it removes>)`** — a removed requirement
  keeps its SHALL NOT sentence and a scenario that tests the absence until it lands. `<athloses>` is one id, a
  list, or a range (`A88.1–A88.4`, every athlos in it). There is no `RENAMED` marker (D-A89-RENAMED (a)): a
  rename is `MODIFIED` quoting the old title.
- **Scenario:** `- **R<n>.<m> — <title>.** GIVEN … · WHEN … · THEN …` and its test. A scenario belongs to the
  athlos tagged at its end (`· A88.2`); untagged, to the first athlos its requirement names; under a range, to
  every athlos in the range.
- **Test reference:** `unit <file>::<name>` · `twin <file>::<name>` · `conf <scenario path>` · `live M<n>` (a
  row of the project's measurements file, written when the live run is done).
- **The tests of one requirement live in one test module** (D-SPEC-TEST-MODULE (a)); a scenario may name several
  references, separated by `;`. A `twin`, `conf` or `live` reference lives where its kind lives and is not counted.
- **The table at the end** (athlos → requirements) is a view of the tags; the check fails when it disagrees.
- **The SHALL sentence may take an EARS form** (D-SPEC-EARS (a)) — `WHEN <trigger> THE SYSTEM SHALL …`, `WHILE
  <state> …`, `IF <unwanted condition> THEN …`, `WHERE <feature> …` — when the trigger is the point of the
  requirement; it is never required, since the scenarios carry their GIVEN and WHEN.
- **An open question stays where it stands** (D-SPEC-OPEN-MARKER (a)): `[OPEN D-<code>: <the question>]` in the
  requirement or scenario it blocks, as spec-kit's `[NEEDS CLARIFICATION]`; the same code is listed in the
  design's *Open*. The answer replaces the marker with the decided text.
- **The ground** (D-A89-SPEC-TRACE (a)): every `ADDED` requirement of a new specification names the decision
  it comes from — `ADDED (ADR 0034/D17)`, or a decision code where no block holds it. A delta's requirement
  may name one and need not: a medium change carries at most one decision. **The ground outlives its marker**
  (D-A89-LAND-GROUND (a)): landing turns `ADDED (ADR 0034/D17)` into `· ground ADR 0034/D17`, as in
  `### R4-<name> — <title> · ground ADR 0034/D17 · A89.2`, so the way back from a test (§8) does not end at the landing
  commit. `ground` is not a marker: a landed specification keeps it, and the ground's stage (§7) reads it as it
  reads the marker's.

### 4.0 Verification kinds — how deep a scenario is proved (D-SPEC-VERIFY-KINDS (a))

A `unit`, `twin`, `conf` or `live` reference says that a test exists and passes. Some scenarios need more, and a
specification that only says "prove it on Kani" is useless to the agent that builds it and to the owner who
accepts it until it says what is proved, within which bounds, and what counts as a pass. Such a scenario names a
**verification kind** and its **criterion**:

| Kind | What it proves | The criterion states |
|---|---|---|
| `perf` | time, cycles or instructions, allocations or stack depth stay within a bar | the measure, the bar and the input; the result is a row `M<n>` |
| `proof` | a property holds for every input within the bounds, not only for the examples | the property, the bounds (an unwind limit, an input size) and the harness |
| `ub` | code across a safe/unsafe boundary has no undefined behaviour | the tests run under the checker and the boundary they cross |
| `fault` | the system keeps its stated behaviour when a named point fails | the fault points, the failure injected and the behaviour expected |
| `mutation` | the scenario's tests fail when the code under them is corrupted | the code mutated, the tests run and the survivors allowed — none, or each one justified |

A kind is written as a reference beside the test it deepens, its criterion in brackets:
`mutation tools/spec.py [tests meta/tests/test_spec.py; survivors 0]`. The exact grammar is fixed when the check
learns it.

- **The tool is the language profile's.** The specification names the kind and the criterion; which tool runs it
  in a language — cargo-mutants or mutmut, Kani, Miri, criterion — is named once in that language's profile.
- **Scale and risk decide when a kind is required** (§3.1), never the size of the diff: a change whose unchecked
  assumption is a performance bar carries `perf`; a change that adds or crosses unsafe code carries `ub`; a new
  public contract carries `mutation` over the tests of its scenarios; `proof` and `fault` are chosen where a wrong
  result is costly — money, data, safety — and the choice is reviewed with the specification.
- **The check sees the criterion, not its quality:** it fails a kind with no criterion and a kind the project's
  profile names no tool for; whether the bar is the right one stays with the review.
- **`mutation` comes first,** built on A91.3's `prove` tool, which shows that a test fails without the change — the
  simplest mutant.

### 4.1 Where a specification lives (D-A89-SPEC-HOME, D-A89-SPEC-LAYOUT (a))

In `docs/specs/`, whose folders repeat those of `docs/design/`: `docs/design/work-orchestration/trunk.md` has
`docs/specs/work-orchestration/trunk.spec.md`. The specification is the contract between the design and its
tests, not an appendix of the design, so it has a folder of its own; the header's `Design:` link and the
design's link to its specification cross the two trees. The check finds a specification by its file name, so a
name is unique across `docs/specs/`. `specs/` joins the folder names of ADR 0023/D06.

### 4.2 A change to a landed specification — the delta file (D-A89-SPEC-DELTA (b))

A landed specification keeps no marker (§6), so a change to it cannot be written in it. It is written in a
**delta**, `<subject>.<id>.delta.spec.md` beside it — `docs/specs/work-orchestration/trunk.A90.1.delta.spec.md`
— `<id>` the athlos that brings it (D-A89-DELTA-BY-ERGON (a): an athlos, never an ergon or a task id, since `land`
works per athlos):

- **Its own header and stage:** `> **Stage: proposed | accepted.** Delta of: <link to the specification>.` A
  delta is never `landed`: landing deletes it (§6).
- **Its requirements carry markers,** as in a specification that has not landed. An `ADDED` one takes a
  number above every number of its specification and of every other open delta of it; a `MODIFIED` or
  `REMOVED` one keeps the number of the requirement it changes and quotes the sentence it replaces.
- **Its steps resolve in the delta,** which tags the athlos; after landing the same ids resolve in the
  specification, so the athlos's steps stay valid.
- **Two open deltas of one specification** are two files, each with its stage; whichever lands second is
  read against the specification as the first left it.
- **The name ends in `.spec.md`** so that the record's one glob finds it: no delta escapes the check.

Until a specification lands, a change is written in the file itself, as before: every requirement there still
carries its marker. A new subject is a new specification, never a delta.

### 4.3 How a requirement is named — the variants (D-A89-REQ-ID (a): V4)

**The problem, in the owner's words:** a reference such as `R6.11` is a number; in a session, a report or a
design the owner cannot tell what it is about without opening the specification, nor see that two
requirements say the same thing. OpenSpec answers this by making the heading the identity
(`### Requirement: <name>`). Taken already, and not reopened here: the separator inside an athlos id stays `.`
(`A89.2`); a requirement's number is the specification's, not the task's (`spec-notation#R6`); open requests
keep no ledger (codes stay in the design or task); a kind is named by its letter — `R` a requirement, `D` a
decision request, `G` an action request.

**What others do.** OpenSpec and Gherkin identify by name (the heading, the `Scenario:` line); a rename is its
own operation (OpenSpec's `RENAMED`). spec-kit (`FR-001`), Kiro ("Requirement 1") and EARS-based sets number
and keep the statement beside the number. DOORS, Jama and Polarion keep the id and the title as two fields and
show both wherever an id is shown. PEPs, Rust RFCs and KEPs pair a number with a short name
(`1287-in-place-update-pod-resources`), and so do akmon's ADR files; a Stack Overflow address carries a slug
the server ignores.

The same requirement and scenario in each variant (today: `R14`, `R14.1`):

| | V1 — the heading is the identity (OpenSpec) | V2 — number, title shown with it | V3 — a short name is the identity | V4 — number and short name |
|---|---|---|---|---|
| Heading | `### Requirement: A landed requirement keeps its ground` | `### R14 — A landed requirement keeps its ground` (as today) | `### keeps-ground — A landed requirement keeps its ground` | `### R14-keeps-ground — A landed requirement keeps its ground` |
| Scenario | `#### Scenario: landing keeps the ground` | `R14.1 — landing keeps the ground` | `keeps-ground.1 — landing keeps the ground` | `R14.1 — landing keeps the ground` |
| Step of an athlos | `- [ ] A landed requirement keeps its ground / landing keeps the ground` | `- [ ] R14.1 — landing keeps the ground` (the title written by the tool, ignored when matched) | `- [ ] keeps-ground.1` | `- [ ] R14.1 keeps-ground` |
| Reference in prose | `spec-notation` « A landed requirement keeps its ground » | `spec-notation#R14` (a landed requirement keeps its ground) | `spec-notation#keeps-ground` | `spec-notation#R14-keeps-ground` |
| Tool output (`show`, `check`) | the heading | number and title | name and title | number, name and title |
| Matched by | the exact heading text | the number | the name | the number; the name is checked against the heading |

**The cost of working with each** — what the owner and an agent pay every day, the build and the migration
left out:

| | V1 | V2 | V3 | V4 |
|---|---|---|---|---|
| Reading a reference in a session or a text | best: the meaning is the id | good where the title is written beside it; a bare `R14` in a commit message or a grep stays opaque | good: 2–4 words of meaning | good: order and meaning |
| Length in steps, tests' docstrings, tables | 40–80 characters | 5 in the id, + the title where shown | 15–25 | 20–30 |
| Rewording a requirement | changes its identity: every step and reference breaks; needs a `RENAMED` marker (rejected as D-A89-RENAMED) | free: the title copies are rewritten by the tool, the check flags a stale one | free: the name stays while the title changes; a name that no longer fits is renamed by `MODIFIED` | free for the title; a name change is flagged at every reference and rewritten by the tool |
| Seeing that two requirements duplicate each other | by reading the headings | by reading the titles the tools print | a clash of names is a signal; near-duplicates still by reading | as V3 |
| Two branches adding one at a time | collide only on the same heading — a real duplicate | collide on the number, a meaningless clash, renumbered at landing (R8.3) | collide only on the same name — usually a real duplicate | collide on the number, as V2 |
| Typing and grepping | long and fragile: one typo breaks the match | short; `grep -F 'R14'` also finds `R140` | short and unique | the number or the name, both unique |
| Who invents what | nobody — the heading is written anyway | nobody | the architect names each requirement | the architect names each requirement |
| Fits the built check (A89.1–A89.3) | the parser, the steps, the tags, the delta rules all rewritten to names | as built, plus the title rule | the numbers become names everywhere; order by position | as built, plus the name in the heading and the name rule |

**Reading.** V1 buys readability with fragility: an identity made of a sentence breaks on every rewording,
which is why OpenSpec needs `RENAMED`. V2 is the cheapest to work with where tools print, and leaves a bare
number wherever a person writes by hand. V3 gives every reference its meaning and turns a clash between
branches into a duplicate signal, at the price of naming each requirement and of losing the order in the id.
V4 keeps what the check already does (the number) and adds the meaning a person reads; the name is checked
against the heading, so it cannot drift.

**Decided — V4** (D-A89-REQ-ID (a)): the number stays the identity the tools match, the short name makes every
reference readable without opening the file, and the check keeps the two together. The owner's reason for the
name over a bare number: when two branches clash on a number, the short names show at once whether the
specifications differ, so the conflict is easier to trace. The rules:

Every numbered thing of the method has the same three parts — a **number** tools match, a **name** of 2–4
lowercase words joined by `-` (the first starting with a letter), and a **title** — and is written as **one
token everywhere**, the number first and whole: `<number>[.<sub>]-<name>`. The second opinion on this design
(an independent audit) adjusted the first draft to this shape (D-A89-REQ-ID-ADJUST (a)); every tracker and
spec tool it compared puts the whole number first and treats the name as decoration — this design keeps the
order and checks the name, because a name that must match turns into a checksum on the number: after two
branches clash and one renumbers, every citation that kept the old number carries the wrong name and fails.

| Thing | Number | Name — where it lives | Title — where it lives | Token |
|---|---|---|---|---|
| requirement | `R14` | its heading | its heading | `R14-keeps-ground`; across specifications `spec-notation#R14-keeps-ground` |
| scenario | `R14.1` | its requirement's | its line | `R14.1-keeps-ground` |
| athlos | `A89.2` | the athlos file's `name` | its plan line | `A89.2-spec-carriers` |

1. **The definition carries the token** — `### R14-keeps-ground — <title> · …`; a requirement without a name, or
   two with one name in one specification (its delta files included), fail the check.
2. **One token everywhere** — prose, reports, briefs, chat, tool output, steps (`- [ ] R14.1-keeps-ground`, the
   bare `- [ ] R14.1` still valid), commit subjects, a branch (`_aitna/A89.2-spec-carriers`) and a worktree folder
   (`.worktrees/A89.2-spec-carriers`; the move rides C233, ADR 0028/D04 amended). One `grep -F
   R14-keeps-ground` finds the definition, every citation and every step.
3. **The name is checked where a person wrote it** — a citation and a step: one whose name is not the
   definition's fails, the fix naming the right one. A token is resolved by the longest known name of its
   number, so prose such as `the R14-keeps-ground-related rule` is no false failure. **Out of the check's
   scope:** code spans and fenced blocks (examples), archived reviews and experiment results (point-in-time
   records), and a citation of an unknown specification, which is a warning. A branch and a folder are matched
   by the number only: renaming an athlos never forces a branch rename.
4. **A rename is a tool's job** — `akmon tool spec rename R14 <new-name>` rewrites the definition, every citation
   and every step; while a delta that renames is open, both names pass, and after it lands only the new one.
   `MODIFIED` quotes the old name with the old title.
5. **Tools print the token, then the title** — `R14-keeps-ground — A landed requirement keeps its ground`,
   `A89.2-spec-carriers — the carriers (pipeline, roles, skill, tool verbs)` — and match by the number.
6. **Inside its own specification** a bare `R14` or `R14.1` stays valid, and so do lists and ranges in the
   athlos table (`R10–R14`): the file is the context.
7. **The task key** a number starts with (D-TASK-KEY-REF (a)): the key of the project's **primary tracker**,
   named in its record, is written bare — `A89.2-spec-carriers` in akmon, `AI-27.2-fix-login` in a project run
   from Jira; a key of any other tracker carries its resource, as ADR 0036/D01 names it — `github:135.1-fix-login`,
   `jira:AI-27`, `local:A94`. In a **name** — a branch, a worktree folder, a delta file — the `:` becomes `_`
   (`_aitna/github_135.1-fix-login`), since no git branch and no Windows file name may carry a `:`; the resource is
   a known lowercase word, so the name reads back unambiguously. The key grammar is `[A-Z]\d+`, `_T\d+`,
   `[A-Z][A-Z0-9_]*-\d+` or the digits of an issue number, optionally behind `<resource>:` or `<resource>_`.

## 5. The link to the plan, the athlos, the brief and the report

### 5.1 Steps are scenario ids (D-A89-STEPS (a))

An athlos step that implements a scenario carries its id, and may carry its requirement's name after it as one
token (§4.3, amended by D-A89-REQ-ID-ADJUST (a)): `- [ ] R2.3` or `- [ ] R2.3-keeps-ground`; a name, when written,
is checked. Its text and its test are read
from the specification, which is their one owner. Numbers repeat across specifications (`R3.1` exists in more than one), so an
id resolves in the specification that tags the athlos; an athlos tagged by two specifications writes the longer
form `<spec>#R3.1` for every step. Steps outside the specification — a registration, a document
moved — are free text and never start with `R<digit>`. The check holds the two sets equal: every scenario that
belongs to the athlos is a step, and every `R` step is a scenario of that athlos.

The **brief's accept-when** is the athlos's list of ids, by reference — the orchestrator never restates a
scenario. The **report** returns each id with its status and the output of its test, and lists separately any
behaviour it added that no scenario names — an out-of-scope finding for the orchestrator to route.

### 5.2 State is derived, never stored (D-A89-STATE (a))

The specification holds no "green" state; neither does the plan (ADR 0029/D08). A scenario is **green** when its
step is checked, its test exists and the project's test run passes it. The check verifies the first two; the
runner owns the third, and `spec verify <athlos>` hands it each scenario's `unit` tests (R16). A scenario whose step is not checked is **exempt** from the existence check — that is how
an unbuilt requirement is allowed, without a marker to forget. The file-wide "specified, not green" header is
replaced by the stage.

## 6. Landing (D-A89-ARCHIVE (a), D-A89-LAND-UNIT (a))

Landing is OpenSpec's *sync* and *archive* in one commit. It is done **per athlos** (§6.1): an athlos lands the
requirements tagged with it, and a specification becomes `landed` when the last of its athloses has landed and
no marker is left. A delta lands the same way into its specification: its requirements, markers resolved, take their places in
number order, and the delta file is deleted in the same commit. Git is the archive — no `changes/` or
`archive/` folder is kept, and the landing commit names the athlos, from which its ergon and its task follow.

1. **Markers resolve.** `ADDED` is dropped, and its ground stays as `· ground <decision>` (§4,
   D-A89-LAND-GROUND (a)). `MODIFIED` — the statement it names is changed at its owner (the
   other specification, design or document) and the marker dropped. `REMOVED` — the requirement leaves the file
   and the behaviour's other mentions are removed. Another specification that a `MODIFIED` named is flagged by
   the check until the modifying one lands (ADR 0010 §4's dependency invalidation).
2. **The specification stays** as the block's living contract: every scenario keeps its test, so the next
   change is a delta against it.
3. **The design's current truth is rewritten** from the landed requirements; its *Open* is empty and its resume
   point says built.
4. **The user's documentation follows** — the README, `tools/README.md`, a shipped pipeline or profile — and
   only now, from the landed text. This is the practice's "the spec becomes the documentation".
5. **`Stage: landed`.** The check then requires no marker and an existing test for every scenario.

### 6.1 The delta is the athlos's, and it lands before the merge request (D-A89-LAND-UNIT (a))

A new piece of work against an accepted or landed specification does not edit the main specification: it
writes its **delta** — the requirements it adds, modifies or removes, tagged with its athlos — in the
specification itself while that one is not yet `landed`, in a delta file (§4.2) once it is. The main
specification on the target branch therefore holds only what was built and checked. The delta becomes
the main specification **at the end of the athlos, before the merge request**, never after it:

1. **Order on the job branch:** implement → verify (the named tests pass) → the athlos's review and its
   fixes → **land** → the carry (ADR 0029/D09) or an autonomous run's pull request. Landing is a commit of its
   own and the branch's **last commit that touches the contract** — the specification, its delta, or a test
   a scenario of the athlos names — so the review reads the delta and the merge request carries its result. A
   later merge of the target branch does not count; a later commit that touches none of them is ordinary code.
   **A change to the contract after landing is fixed forward** (D-A89-LAND-LAST (a), the owner's rule): it is
   written as a marker under the athlos's tag and landed again, so the new landing commit is the last one.
   History is never rewritten to put the landing commit back at the end.
2. **What the athlos lands:** `akmon tool spec land <athlos>` resolves the markers of the requirements tagged
   with that athlos only, merges and deletes the athlos's delta file, and prints which design sections and
   user documents must follow (§6 steps 3–4), which the architect writes in the same commit.
3. **Landed whatever the stage.** A requirement with no marker is landed even in a specification that is still
   `accepted` because other athloses have not landed; a later change to it is `MODIFIED` under the new athlos's
   tag, in place while the specification is not `landed`, in a delta after.
4. **No merge request before landing.** `akmon tool spec pack <athlos>` — the entry of the review before a
   carry or a pull request (§6.2) — refuses a branch whose athlos still holds a marker or a delta file, naming
   `spec land <athlos>` as the fix; this is the practice's "archive before the PR": the target branch never
   receives a delta as if it were the contract.
5. **Git is the archive.** The landing commit names the athlos; the delta as reviewed is the parent of that
   commit, so no `changes/archive/` folder and no date are kept.
6. **A requirement shared by several athloses lands with the last of them** (D-A89-MULTI-ATHLOS (a)): `land`
   resolves a requirement's marker only when every other athlos its scenarios belong to has all its steps done;
   otherwise it keeps the marker and prints which athlos the requirement waits for. A clash between two
   athloses' branches is the orchestrator's: it resolves it as it accepts each athlos's result, in the order
   they are ready.
7. **A removed requirement takes its steps with it** (D-A89-REMOVED-STEPS (a)): when a `REMOVED` requirement
   leaves the file, `land --apply` deletes its scenarios' steps from the athlos files through `park`'s writer,
   so the check stays clean without a manual step; the athlos files are local and not committed.

This replaces "when the last athlos of a specification is done, the architect lands it": with parallel job
worktrees (ADR 0034) a specification-wide landing leaves every delta open until the slowest athlos ends, and
the branches diverge on the contract for that long.

### 6.2 Parallel changes meet at the merge — the three texts (D-A89-PACK (a))

Two athloses may land into one specification. There is no landing lock: the second landing over an already
landed text shows up as a git conflict in the specification, resolved against both athloses' requirements and
tests; a contradiction that cannot be reconciled is the owner's decision, and in an autonomous run it is
flagged on the pull request. An overlap in meaning without a textual conflict is the external review's — a
person or another agent, never the implementing one (ADR 0024's second opinion). `akmon tool spec pack <athlos>`
builds what that review reads, and review-flow names it:

- **The target is merged in first.** When the target branch's head is not an ancestor of the job branch's
  head, the pack asks to merge it; otherwise the review reads the specification against a stale target.
- **Three texts:** the specification at the merge base, the specification and the delta at the parent of the
  last landing commit (what was reviewed), the landed specification at the head (what the target receives). A
  commit after the landing commit that touches the contract is a finding, fixed forward (§6.1 item 1).
- **Against the target:** a `MODIFIED` or `REMOVED` quote that differs from the target's text, and an `ADDED`
  number the target took for another block after the merge base (D-A89-5-PACK-HELD (a)), are findings.

### 6.3 A large change merges its specification first (D-A89-SPEC-FIRST (a))

A large change (§3.1) carries its design and its `accepted` specification into the target branch **before**
its implementation athloses, and each athlos branches from it; a medium change keeps its requirements on its
own job branch. The target then holds a contract the owner checked — first the accepted specification, then
each athlos's landed requirements — and never a requirement that was neither accepted nor built.

### 6.4 The implement stage starts clean (D-A89-FRESH-SESSION (a))

The accepted specification is committed before stage 3, as a checkpoint, and the implementation starts in a
fresh session in its job worktree, from the brief ([sessions-and-checkpoints](sessions-and-checkpoints.md) §3.7)
— never in the session that discussed the specification, whose rejected options would leak into the code.
`pipelines/spec-flow.md` carries it as one line of stage 3.

## 7. The check

A program reads every specification the project's record names and fails when:

- a requirement has no scenario, or a scenario no test reference;
- a scenario's step is checked and its test does not exist (a `live M<n>` whose row is missing included);
- an athlos's `R` steps and its scenarios differ, or the summary table disagrees with the tags;
- a specification names an athlos no ergon plan declares;
- a step is checked in a specification that is not `accepted`; a `landed` one keeps a marker;
- a `MODIFIED` names a requirement of another specification — that one is listed as stale until the first lands;
- an `accepted` or `landed` specification keeps an `[OPEN …]` marker;
- a test reference is an absolute path, or a bare file name where the record names no `[test] root`
  (D-A89-TESTREF (a): every path is written from the project root);
- a delta's specification is missing or not `landed`, an `ADDED` number of a delta repeats one of its
  specification or of another open delta, or a `MODIFIED` or `REMOVED` one names a number its specification
  does not hold;
- an `ADDED` requirement of a new specification names no ground (§4); a project may set `[spec]
  require_ground = false` while it grounds its older requirements, and then each one without a ground is a
  warning, never silence (D-A89-REQUIRE-GROUND (a));
- *listed, not failed:* a requirement whose `unit` references span more than one test module;
- a verification kind states no criterion, or names a kind the project's profile gives no tool for (§4.0).

Added from the practice (§13):

- **The drift of landed tests** (D-A89-DRIFT (a)): `spec check --base <ref>` (`<ref>` defaults to the merge
  base with the target branch) fails when a test that a landed requirement's scenario names was changed or
  deleted since `<ref>`, while no requirement tagged with the branch's athlos marks that requirement `MODIFIED`
  or `REMOVED`. A Python test is compared by its function's source (`ast`), so an edit to a neighbour in the
  same file is not drift; any other test by its file. Without it, a "small" fix can rewrite an accepted
  contract silently: the test still passes, because it was changed to pass.
- **The ground runs ahead of nothing** (D-A89-GROUND-STAGE (a)): an `accepted` or `landed` specification whose
  ground names an ADR block that is not accepted is a finding — a specification is never ahead of the decision
  it rests on.
- **The landing commit is last** (D-A89-LAND-LAST (a)): `spec pack <athlos>` fails a branch whose athlos's
  requirements keep a marker or whose delta file remains, and a commit after the last landing commit that
  touches the contract (§6.1 item 1); each finding names the fix forward — mark the change under the athlos's
  tag and run `spec land <athlos>` again — never a rewrite of history.

**Where no plans exist** — CI, a fresh clone — the rules that read plans are skipped, and the check says so in one
line (D-A89-NOPLANS (a)); it finds the plans through the shared ergon root, so a job worktree reads the main
checkout's.

**Each finding names its fix** (D-CHECK-FIX-HINT (a), [rules/code.md](../../../rules/code.md)): the file, the
line, the rule that failed, and what makes it pass — `R2 has no scenario: add a line "- **R2.1 — …**" with its
test reference`. An agent reads the finding and acts without another round.

**It ships.** The method is akmon's for every project, so the check is a shipped tool — `tools/spec.py` with its
JavaScript twin (ADR 0020), `akmon tool spec check` — reading the specification paths from the project's record
(`[spec] paths`, default `docs/specs/**/*.spec.md`) and the plans from its `<DEV>/.ergon/`. akmon registers it
in its own `[check]` (A89.1); `akmon init` offers it to a consumer (A89.2, R6.8).

**It lands first** (D-A89-FIRST (a)): A89.1 comes before the trunk, so every athlos of the trunk is checked
from its first step.

## 8. Carriers — how the method reaches an agent (D-A89-CARRIER (a))

| Option | What | Cost and weak spot |
|---|---|---|
| **(a) a pipeline, a tool and a thin skill** | `pipelines/spec-flow.md` owns the cycle (§3) and its scale (§3.1); design-flow, code-flow and review-flow each name the stage they serve and link to it; the architect, engineer and review roles name their stages; `akmon tool spec check|show <athlos>|land` carries the mechanics; a skill `spec` is the entry a person or an agent calls (`explore`, `propose`, `apply`, `verify`, `land`), and only routes to the tool and the pipeline stage, restating no rule | one pipeline, three pipeline sections, three roles, a tool with its twin, a skill; the skill is one more carrier to keep pointing at the right place |
| (b) pipelines and a tool, no skill | the stages folded into the three pipelines | cheapest; the cycle is scattered over three files, and a person has no single entry like OpenSpec's commands |
| (c) a skill only | the cycle written in the skill, like OpenSpec's slash commands | a skill loads only when triggered, so a role that does not trigger it never sees the rules; it would restate the pipelines |
| (d) install OpenSpec | its CLI, its `openspec/` tree | rejected by ADR 0010 §4 and ADR 0023/D08: a parallel tree, a node dependency with no twin, a layout that fights `docs/design/` and the ergon |

Chosen (a): the pipeline is akmon's carrier for *how to work*, the tool for what a program can do, and
the skill gives the method one name to call — the role of OpenSpec's commands — without owning a rule. Its
hooks are the ones akmon already has: the check in the pre-commit step, and `park hold` refusing the lease of an athlos
whose specification is not `accepted`.

**The way back from a test** (D-A89-SPEC-TRACE (a)) is a `show` form: `akmon tool spec show --test
<file>::<name>` prints the scenario that names the test, its requirement, the requirement's ground and athloses,
and the specification's design — every link read from the references §4 already requires, none written in the
test. A test may still say in its docstring which specification it serves; nothing reads it.

## 9. Grounds

**The check is a checker, not prose.** A rule a program can check lives in the checker ([rules/code.md](../../../rules/code.md)).

**One owner per fact.** The scenario's text in the specification, its state in the steps and the test run, the
document's acceptance in its stage line.

**Markdown is OpenSpec's own carrier.** Its specifications are Markdown with fixed headings; what makes them a
contract is the grammar and its check, which §4 and §7 give here.

## 10. Decisions taken

| Code | The owner's answer | Where |
|---|---|---|
| **D-ORCH-SPEC** | (a) the notation as akmon's own for every design, with its check | ADR 0023/D08 |
| **D-A89-STEPS** | (a) a step carries the scenario id, and may carry the name as one token, which is then checked (amended by D-A89-REQ-ID-ADJUST (a)); the check holds steps and scenarios equal | ADR 0023/D08, §5.1 |
| **D-A89-STATE** | (a) state is derived: a checked step, an existing test, a passing run; no marker | ADR 0023/D08, §5.2 |
| **D-A89-ARCHIVE** | (a) landing resolves the markers, keeps the specification as the living contract, rewrites the current truth and the documentation; `REMOVED` added | ADR 0023/D08, §6 |
| **D-A89-FIRST** | (a) the check lands before the trunk; it ships, since the method is akmon's for every project | §7, the track README |
| **D-A89-CARRIER** | (a) `pipelines/spec-flow.md` owns the cycle and the scale; the three pipelines and three roles name their stages; `akmon tool spec check\|show\|land`; a thin skill `spec` as the entry | ADR 0034/D17, §8 |
| **D-A89-TESTREF** | (a) with the owner's rule: a path is written from the project root — it reads the same in the repository and on disk — and never as an absolute local path; a bare `unit` file name resolves from the `[test] root` the record names; `twin <file>::<name>` where a twin exists, a bare `twin` listed, not failed; `;` separates references; a note in parentheses is ignored | ADR 0023/D08, §7 |
| **D-A89-NOPLANS** | (a) with no plans (CI, a fresh clone) the plan-based rules are skipped with one line; plans are read through the shared ergon root, so a worktree reads the main checkout's | §7 |
| **D-SPEC-OPEN-MARKER** | (a) an open question is marked in place, `[OPEN D-…: …]`; an accepted specification keeps none | ADR 0023/D08, §4, §7 |
| **D-SPEC-EARS** | (a) the EARS form is allowed for the SHALL sentence, never required | ADR 0023/D08, §4 |
| **D-CHECK-FIX-HINT** | (a) a finding an agent reads names what fixes it | `rules/code.md`, §7 |
| **D-A89-SPEC-HOME** | a folder of its own, `docs/specs/`: the specification ties the design to its tests, not only to the design | ADR 0023/D08, §4.1 |
| **D-A89-SPEC-LAYOUT** | (a) the folders of `docs/specs/` repeat those of `docs/design/` | ADR 0023/D08, §4.1 |
| **D-A89-SPEC-DELTA** | (b) a change to a landed specification is a delta file, `<subject>.<id>.delta.spec.md`, with its own stage; landing merges it and deletes it; git is the archive. The `.spec.md` ending is the owner's, so one glob finds every delta | ADR 0023/D08, §4.2, §6 |
| **D-A89-SPEC-TRACE** | (a) the way back from a test is computed — `akmon tool spec show --test <file>::<name>` — and an `ADDED` requirement of a new specification names its ground; a test carries no scenario id | ADR 0023/D08, §4, §8 |
| **D-A89-R789-ACCEPT** | (a) requirements R7–R9 accepted as written; the specification stays `accepted` | spec-notation.spec.md R7–R9 |
| **D-A89-REQ-FOLDER** | (b) no `docs/requirements/`: a standing requirement is a specification's; one with no test yet stays in its design, waiting for its specification | ADR 0023/D06 |
| **D-SPEC-VERIFY-KINDS** | (a) the kinds `perf`, `proof`, `ub`, `fault` and `mutation`, each with its criterion; the profile names the tool; scale and risk decide when one is required; `mutation` first, after A91.3 | §4.0, §7, A89.3 |
| **D-SPEC-TEST-MODULE** | (a) the `unit` tests of one requirement live in one module; the check lists a requirement whose tests span modules and does not fail it; `twin`, `conf` and `live` are not counted | §4, §7, A89.3 |
| **D-A89-SCALE** | (a) the scale table as written: the signals are the athloses, a public contract, a rule for other work, the owner's decisions and an unchecked assumption — not the size of the diff | ADR 0034/D17, §3.1 |
| **D-A89-LAND-UNIT** | (a) a piece of work writes a delta; it lands per athlos as the job branch's last commit touching the contract, after the athlos's review and before the carry or the pull request; a requirement without a marker is landed whatever the stage. Amends D-A89-ARCHIVE's "when the last athlos is done" | ADR 0023/D08, §6, §6.1 |
| **D-A89-LAND-LAST** | (a) with the owner's rule: `spec pack` fails an unlanded athlos and a change to the contract after its landing; it is fixed forward — a marker under the athlos's tag and a new landing — never by rewriting history | ADR 0023/D08, §6.1, §7 |
| **D-A89-PACK** | (a) the review of a branch that changes a specification reads three texts, with the target merged in first and its findings against the target | ADR 0023/D08, §6.2 |
| **D-A89-5-PACK-HELD** | (a) an `ADDED` number is a clash only when the target's block differs from the merge base's; a block both hold alike is the branch's to edit | §6.2, spec R11.3 |
| **D-A89-SPEC-FIRST** | (a) a large change carries its accepted specification into the target before its implementation athloses | ADR 0023/D08, §6.3 |
| **D-A89-DRIFT** | (a) `spec check --base` fails a landed scenario's test changed with no marker under the branch's athlos; a Python test compared by its function's source, any other by its file | ADR 0023/D08, §7 |
| **D-A89-GROUND-STAGE** | (a) a ground on an ADR block that is not accepted fails under an accepted or landed specification | ADR 0023/D08, §7 |
| **D-A89-FRESH-SESSION** | (a) the accepted specification is committed first; the implement stage starts in a fresh session from the brief | §6.4 |
| **D-A89-RENAMED** | (a) no `RENAMED` marker: a rename is `MODIFIED` quoting the old title | ADR 0023/D08, §4 |
| **D-A89-MULTI-ATHLOS** | (a) a requirement tagged with several athloses lands with the last of them; the others keep its marker; clashes between branches are the orchestrator's at acceptance | §6.1 |
| **D-A89-REMOVED-STEPS** | (a) `land --apply` deletes a removed requirement's steps from the athlos files through `park` | §6.1 |
| **D-A89-REQUIRE-GROUND** | (a) `[spec] require_ground = false` turns a missing ground into a warning, never into silence | §7 |
| **D-A89-REQ-ID** | (a) V4: a requirement and an athlos have a number, a short name and a title, and are cited in one form everywhere, `<number>-<name>`; a requirement's citation is checked against its heading; tools match the number | ADR 0023/D08, §4, §4.3 |
| **D-A89-DELTA-BY-ERGON** | (a) a delta file is named by its athlos only; a name by an ergon or a task id is a `delta-name` finding | §4.2 |
| **D-A89-LAND-BEFORE-R14** | (a) A89.2 and A89.3 carried without `land`; A89.4 builds R14 first, then lands them, fixed forward | §6.1, §12 |
| **D-TASK-KEY-REF** | (a) the primary tracker's keys bare, another tracker's behind `<resource>:`; `:` becomes `_` in a name | ADR 0036/D01, §4.3 rule 7 |
| **D-A89-REQ-ID-ADJUST** | (a) one token `<number>[.<sub>]-<name>`, the number first and whole, in the definition, steps, citations, branches and folders; the name checked in citations and steps, resolved by the longest known name; code, examples and archives out of scope; `spec rename`; branches matched by number | ADR 0023/D08, ADR 0028/D04, §4.3, §5.1 |
| **D-A89-LAND-GROUND** | (a) landing keeps an `ADDED` requirement's ground as `· ground <decision>`; it is not a marker | ADR 0023/D08, §4, §6 |
| **D-C254-SHAPE** | (a) `spec verify <athlos>` as built: only `unit` references run, through `[test].runner` with the test ids appended, one run per scenario, the run's whole process group stopped when it ends; `twin`, `conf` and `live` are `not run` with the reason (`live`: whether its row exists); an unwritten test is `open` on an unchecked step and `missing` on a checked one; a failing unchecked step is reported and does not change the exit; a limit of 900 s and a tail of 20 lines (data); a start failure names its errno code, a signal its number; exit 1 for a checked `fail` or `missing`, 2 for no runner or one that cannot be read | spec-notation.spec.md R16, §5.2 |
| **D-C254-RUNNERS** | (a) one runner, `[test].runner`; a `unit` reference to a test it cannot run shows as `fail`; reopened when such references become more than the odd one (1 of 343 at the decision) | spec-notation.spec.md R16 |

## 11. Open

None.

## 12. Resume point

**Written:** this design; the [specification](../../specs/work-orchestration/spec-notation.spec.md), with R10–R13 for §6.1–§6.4 and §7's
additions; ADR 0023/D08 amended. **Built:** A89.1, the check, landed (R1–R5, grounds kept); A89.2, the carriers, landed (R6, R8.7); A89.3, the home, the delta file and the trace, landed (R7, R8.1–R8.7, R9); A89.4, the change between branches, landed (R8, R10–R14: `spec pack`, drift, the ground's stage, the ground kept at landing, the delta named by its athlos); A89.5, the short name, landed (R15: every heading `### R<n>-<name>`, the name unique in its specification and its delta files and checked in steps and citations, `spec rename`, `show` printing the token and then the title; akmon's 91 requirements named); A89.6, `spec verify`, landed (R16: each `unit` test of an athlos's scenarios run through `[test].runner`, one run per scenario, each step reported, the run's process group stopped when it ends); every specification moved to `docs/specs/` (R7.2).
**Next:** none of A89; the branch and folder form `_aitna/<id>.<n>-<name>` is C233, another tracker's key is C237.

**Exception, D-A89-LAND-BEFORE-R14 (a):** A89.2 and A89.3 are carried without `land`, because `land` keeps
the ground only once R14 is built; A89.4 builds R14 first and then lands A89.3 and A89.2, fixed forward.

## 13. Review of the sources — the practice against this design

Two sources were read against §3–§7: a public guide to OpenSpec's workflow
([Habr, "What is OpenSpec"](https://habr.com/ru/companies/haulmont/articles/1085536/)), and the practice of
running this cycle on tracker-driven tasks, where a task's delta lands before its merge request. What each
brings, and where it goes here:

| The practice | Here | Status |
|---|---|---|
| a change's delta specs are written against the main specs and become them before the merge request (*sync*, *archive*) | §6.1, per athlos, the job branch's last own commit | decided, D-A89-LAND-UNIT |
| no PR before the change is synced and archived | §6.1 item 4; its check §7 | decided, D-A89-LAND-LAST |
| the artifacts are reviewed in order — proposal, specs, design, tasks — before any code | stage 2, review-flow over the specification and the ADR blocks | already held |
| the accepted artifacts are committed as a checkpoint; the implementation runs in a fresh session and its own worktree, so the propose discussion does not leak into it | the job worktree (ADR 0029/D09) and the brief (ADR 0034/D14); the fresh session, §6.4 | decided, D-A89-FRESH-SESSION (§6.4) |
| the task list carries guardrail tasks — unit and integration tests, linters, architecture tests, coverage, mutation testing | the verification kinds (§4.0), the language profile's checks, the pre-commit gate | already held; `mutation` after A91.3 |
| the code is reviewed by another agent than the one that wrote it | the second opinion (ADR 0024) | already held |
| recurring corrections at the propose stage are written into the agents' instructions | the learning run | already held |
| a rename is its own marker, `RENAMED` | `MODIFIED` quoting the old title | decided, D-A89-RENAMED |
| parallel changes meet at the merge; the review reads the specification against the target | §6.2 | decided, D-A89-PACK |
| a large change's accepted specification reaches the target before its implementation | §6.3 | decided, D-A89-SPEC-FIRST |
| a test of a landed scenario changes only with a delta | §7, `--base` | decided, D-A89-DRIFT |
| a specification waits for its ADR grounds | §7 | decided, D-A89-GROUND-STAGE |
| a non-functional requirement is measurable — a bar, not an adjective | `perf` with its criterion (§4.0) | already held |

**Not taken:** OpenSpec's `openspec/` tree and `changes/archive/<date>-<id>/` folders (ADR 0023/D08: git is the
archive, and no date indexes a file); its CLI (§8 option (d)); a proposal file — the task row and the ergon's
plan carry the intent.
