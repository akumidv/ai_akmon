# B5 — The specification: its lifecycle, its notation and its check

> Block of the [work-orchestration track](README.md) · ergon **A89** · specification
> [spec-notation.spec.md](spec-notation.spec.md) · decision: [ADR 0023/D08](../../adr/0023-project-documents-layout.md)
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
| 5 | **land** | the spec turns into an ADR and documentation | §6: the markers are resolved, the design's current truth rewritten, the user's documentation updated | architect | spec `Stage: landed` |
| 6 | **merge** | the merge request | the owner's squash into their branch (ADR 0029/D09), or an autonomous run's pull request | owner | — |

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
- **Requirement:** `### R<n> — <title> · <marker> · <athloses>`. The marker is `ADDED` — or `ADDED (<its ground>)`,
  naming the decision it comes from — `MODIFIED (<the
  statement it replaces, with its owner>)` or **`REMOVED (<the statement it removes>)`** — a removed requirement
  keeps its SHALL NOT sentence and a scenario that tests the absence until it lands. `<athloses>` is one id, a
  list, or a range (`A88.1–A88.4`, every athlos in it).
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
  may name one and need not: a medium change carries at most one decision.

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
— `<id>` the athlos or task that brings it:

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

## 5. The link to the plan, the athlos, the brief and the report

### 5.1 Steps are scenario ids (D-A89-STEPS (a))

An athlos step that implements a scenario carries **only its id**: `- [ ] R2.3`. Its text and its test are read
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
runner owns the third. A scenario whose step is not checked is **exempt** from the existence check — that is how
an unbuilt requirement is allowed, without a marker to forget. The file-wide "specified, not green" header is
replaced by the stage.

## 6. Landing (D-A89-ARCHIVE (a))

When the last athlos of a specification is done, the architect lands it — OpenSpec's archive, in one file.
A delta lands the same way into its specification: its requirements, markers resolved, take their places in
number order, and the delta file is deleted in the same commit. Git is the archive — no `changes/` or
`archive/` folder is kept, and the landing commit names the athlos, from which its ergon and its task follow.

1. **Markers resolve.** `ADDED` is dropped. `MODIFIED` — the statement it names is changed at its owner (the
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
- an `ADDED` requirement of a new specification names no ground (§4);
- *listed, not failed:* a requirement whose `unit` references span more than one test module;
- a verification kind states no criterion, or names a kind the project's profile gives no tool for (§4.0).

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
| **D-A89-STEPS** | (a) a step carries only the scenario id; the check holds steps and scenarios equal | ADR 0023/D08, §5.1 |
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

## 11. Open

None.

## 12. Resume point

**Written:** this design; the [specification](spec-notation.spec.md). **Built:** A89.1, the check. **Next:** the
specification's requirements for §4.1, §4.2 and the ground and `show --test` rules, then the move of every
specification to `docs/specs/` after the trunk's open job branches are carried. A89.2 the carriers — the pipeline, the roles' stages, `show`, `land`, the skill and `park`'s gate (R6).
