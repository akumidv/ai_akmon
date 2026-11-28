# akmon — the operative model

What a consuming project applies to follow the standard. The full vision and rationale live in
akmon's own development layer, which a consumer never loads; this file is the **USE surface** —
the rules, not the why. Self-contained by design.

## Mission and priorities

Help people and AI agents develop projects that achieve their intended goals, through
decisions they can understand, challenge, and verify, with effective investment of human
attention and model tokens.

This is an **economic model of resource allocation**: assess the value of the outcome
against the total effort over the relevant project lifecycle, not the cost of one step.
More time spent designing can reduce implementation and rework costs. For high-leverage
analysis and synthesis, the most capable available model at its highest supported
reasoning effort can be a better investment than repeated mechanical attempts by a
cheaper model. Such up-front spending needs an expected downstream benefit; neither
minimum spending nor maximum effort is an objective by itself. This states the economic
rationale, not a new model/effort binding or a measured return-on-investment formula.

Two connected priorities serve that mission:

1. **Human attention and joint decision quality.** Put the owner's knowledge, experience,
   and judgment to work on goals and consequential choices. Let agents carry routine
   investigation and evidence assembly; reduce avoidable repeated explanation and context
   reconstruction that the owner must supply. Adapt communication to the person while
   preserving independent factual assessment rather than adapting conclusions to obtain
   agreement; keep material choices, uncertainty, and problems visible.
2. **Agent work and token efficiency for quality.** Separate cognitive work through roles,
   delegate bounded work to delegates, select model capability by task kind and leverage,
   reuse skills, and use hooks for the controls a harness can actually deliver. These are
   means to better outcomes, not reasons to maximize agent count or minimize every call.

Truthfulness, meaningful owner control, and product-goal fit constrain both priorities.
Tokens and attention are distinct costs, not interchangeable units; reduced token spend
does not establish lower owner effort or better decisions. The routing policy below
already provides mechanisms for the second priority. The fuller human-interaction
protocol is under design: this mission adds no new approval gate, report-length limit,
automatic decision reopening, or autonomous acceptance authority.

**Reach a result, then refine it.** Fix the acceptance condition at the coarsest scale at
which the work is already a deliverable, and reach it first. Refine afterwards, each
refinement a branch that returns to the trunk with the condition still met. A plan whose
parts are each finished in full detail before any part works has no result until its last
step, and a plan stopped midway leaves nothing usable.

## Decision records and verification

Keep open questions in design/tasks and significant accepted commitments in thematic
ADR blocks with stable identities. Explicit owner acceptance covers a clear scope, not
a file or a magic approval word. One coherent acceptance can cover related blocks;
unchanged decisions are not reapproved because a session, carrier or commit changed.

Tasks own implementation, conformance evidence, limitations and remaining work. Tests
do not prove the product premise, and design acceptance does not prove implementation.
Preserve accepted rationale and partial replacement links; expose a changed premise
before extending the accepted scope. There is no separate D2 approval/landing ledger
or mandatory copied commit hash. [Design-flow](pipelines/design-flow.md) owns the
recording and acceptance procedure.

## 1. Four orthogonal axes (do not conflate)

| Axis | Answers | Values |
|---|---|---|
| **Layer** | *where* an artifact lives + *whom it serves* | SHARED / LOCAL / USAGE |
| **Role** | *who performs* the work + by which pipeline | review / architect / engineer / learn / release |
| **Archetype** | *what* the project exposes outward | package / service / mcp / frontend / job / platform / agent-tooling / custom |
| **Actor** | *who drives* a run, fixed for the run ([0025](docs/adr/0025-actors-and-action-repertoire.md)) | developer / autonomous / guided |

Each is a type dimension (a kind, not a thing). An **agent is not an axis value** — it is the unit of responsibility that works in a role (a mode) on
a layer; a role is the reusable definition (here), and an agent is defined in a project by its charter
(`_aitna/agents/<agent>/README.md`).

## 2. Layer — a decision tree

```
Does this artifact help DEVELOP this project — or USE it from outside?
├─ DEVELOP ─► common to all my projects, or specific to this one?
│            ├─ common       → SHARED → _aitna/akmon/   (this submodule)
│            └─ this project  → LOCAL  → _aitna/{skills,tools,memory,agents,.local}/
└─ USE from outside ► USAGE → root skills/ (+ tools/ where applicable)
```

| Layer | Job | Consumer | Lives in |
|---|---|---|---|
| **SHARED** | assist development in general | any of my projects | `_aitna/akmon/` |
| **LOCAL** | assist development of *this* project | this repo's developer | `_aitna/{skills,tools,memory,agents,.local}/` |
| **USAGE** | assist *using* what the project exposes | a downstream project | root `skills/` (+ `tools/`) |

SHARED+LOCAL point inward (building this repo); USAGE points outward.

`_aitna/` is the **default** dev-layer root, not a hard-coded literal: a project may relocate it
by declaring the root in its `.aitna-root` file (a project-root-relative path, e.g. `tools/ai`);
akmon then mounts at `<dev root>/akmon` and the tooling derives every path from it. No
`.aitna-root` file → `_aitna` ([BOOTSTRAP](BOOTSTRAP.md#a-what-the-agent-does-on-attach)).

The LOCAL layer also holds the working state of a session: the ergons under `<DEV>/.ergon/`, gitignored,
each its own record with no index row, and never referenced from a tracked file
([tasks](pipelines/tasks.md#the-local-layer)). `<DEV>/.local/` holds machine state (learning state,
model overlays). `<DEV>` is the dev-layer root, `<dev root>`.
Development skills live in `<DEV>/skills/`, apart from the shipped root `skills/`.

**Where project documents live.** Lasting knowledge — what a newcomer reads to learn how the project
is built and why — lives in the project's `docs/`: decisions in `docs/adr/`, living designs in
`docs/design/`, beside the architecture and the use documentation. The process and what it found
live in `<DEV>`: the backlog, the roadmap, reviews, measurements, experiments, benchmarks. A
document may cite that evidence; the evidence is not a document to read first. The two paths are
resolved by code, so a project that already keeps its decisions elsewhere keeps them there and,
once the accessor ships, declares it in `<dev root>/.akmon.toml`.

## 3. Role vs agent — the DEVELOP triad

A **role** is a definition (pipeline + requirements + guardrails) and a mode; an **agent** is the unit of
responsibility that works in one or more roles. The three DEVELOP roles split by **cognitive operation** — each mode has
its own definition of good, so one bar cannot optimise all three:

| Role | Operation | Output | Pipeline |
|---|---|---|---|
| [review](roles/review.md) | **analysis** — assess what *is* (state/quality/conformance, problems, bottlenecks) | a findings report | [review-flow](pipelines/review-flow.md) |
| [architect](roles/architect.md) | **synthesis** — design what *should be* (options, trade-offs, contracts, ADRs) | a design + ADR | [design-flow](pipelines/design-flow.md) |
| [engineer](roles/engineer.md) | **realization** — code, tests, refactoring | committed, tested code | [code-flow](pipelines/code-flow.md) |

The three roles are modes of one **development agent** ([agents/development.md](agents/development.md)).
The learning agent ([agents/learning.md](agents/learning.md); pipelines [memory-distill](pipelines/memory-distill.md)
and [learning](pipelines/learning.md)) and the release agent ([agents/release.md](agents/release.md); pipeline
[release](pipelines/release.md)) work in one mode each, `learn` and `release`; both names stay valid in the role
declaration. See [roles/README.md](roles/README.md) and [agents/README.md](agents/README.md).

**The discriminator (routes any task):** does it **decompose** an existing thing to
understand/measure it → `review` · **construct** a new structure/decision → `architect` ·
**realize** a decided structure in code → `engineer`? Declare the active role
(`🧭 role: <name> — <focus>`) and restate it on every switch.

## 4. Archetype

Decides whether USAGE exists and its shape — chosen by the **contract** the project exposes,
not its language. Full taxonomy + per-archetype checklists: [ARCHETYPES.md](ARCHETYPES.md).

## 5. Profiles & guardrails

- **[guardrails/](guardrails/)** — the universal floor, **applied automatically** to every
  project (`_common.md`).
- **[profiles/](profiles/)** — language and environment profiles, **applied automatically**
  by the project's language and by where its code runs (`python.md`, `python-stdlib.md`,
  `js.md`, `rust.md`; the checkable rules are standard linter configurations — ruff's `ruff.toml` for
  Python, oxlint's `oxlint.json` for JavaScript/TypeScript, and the lint tables of `rust-lints.toml`
  that a Rust project copies into its `Cargo.toml`), and domain profiles **opt-in by
  need** (`quant.md`, …).

## 6. The learn loop (how the standard evolves)

`CAPTURE` (one fact → `_aitna/memory/`) → `DISTILL` (recurring facts → a LOCAL skill/tool/agent
or a refined requirement/ADR) → `PROMOTE` (general + proven → akmon via PR) → `PROPAGATE`
(every project on `git submodule update`). Flow is one-way **up**. Two memories kept distinct:
shared project memory (`_aitna/memory/`, in git) vs each assistant's provider-private memory
(distilled *into* the shared one, never the reverse).

## 7. Inheritance contract (agent → role)

An agent's charter (`_aitna/agents/<agent>/README.md`) **links** the akmon roles it works in as the
source of requirements + pipeline and **adds only project specifics** — it does not restate the
roles, so a change here propagates to every project after `git submodule update`.

## 8. Secrets

From the project `.env` only (`*.env` gitignored; `*.env.example` carries empty placeholders).
Never in code, markdown, or commits.

## 9. Tooling

`akmon sync` writes the thin generated vendor pointers (CLAUDE.md, GEMINI.md, …) and hook
wiring from one source; `akmon verify` validates the project contract (it reports, never
modifies); `akmon check` runs the project's own linters and analyzers; `akmon tool <path>` runs
the tools. Each has two implementations with one behavior: Python (`bin/sync.py`,
`bin/verify.py`, stdlib-only, runnable in-tree) and JavaScript under `js/` for a Node project,
which needs no Python (`npx akmon …`).

## 10. Capability tiers — model routing

Roles say *who* performs an operation; tiers say *which model rung* runs it. Delegation is
**by task kind, to delegates run as host subagents**: the main session (the **orchestrator**) decomposes, routes,
integrates results, and talks to the owner — those are never delegated.

The routing gradient embodies one **leverage principle: quality investment ∝ artifact
leverage** (an artifact's error cost plus the operation/evolution cost everything downstream
inherits from it). The higher the leverage, the stronger the model, the fresher the context,
and the closer to the owner the check — so the strongest rung concentrates at a few
high-leverage points (a design fork, the pre-fan-out plan check, the whole-gate
audit) while fan-out execution stays cheap. The **mission and two budgets** above govern
this policy; the tiers are how tokens buy quality where leverage is highest. The shorthand
**tokens + owner attention** names two costs, not a literal sum or a common measurement unit.

| Tier | Runs | Bound to |
|---|---|---|
| **orchestrator** | decompose · route · synthesize · owner dialogue | the session's own model — never overridden |
| **reasoner** | load-bearing drafting: deep debugging, design forks, quant derivation, plan drafts | the orchestrator's rung by default; per-kind floors; escalates on signal |
| **auditor** | clean-context audit of a whole gate's material (`audit`) | the **top of the ladder**, or the auditor-only rung the owner opted into — the highest-leverage check |
| **worker** | delegable realization: exploration, summaries, mechanical edits, gate loops | cheapest adequate rung (`mid` rung for `implement-under-spec`) |
| **second-opinion** | independent review of decisions and code | a model of *different priors* (family), down one ladder, opt-in |

The binding surface is the **task-kind matrix** — a finite named list of operations, kept as
data in the routing registry ([`tools/model_routing/registry.json`](tools/model_routing/registry.json)):

| Task kind | Tier |
|---|---|
| `explore-search` · `summarize` · `mech-edit` · `test-scaffold` · `doc-sync` · `validate-loop` | worker |
| `implement-under-spec` | worker (mid rung) |
| `debug-deep` · `design-fork` · `quant-derivation` · `plan-draft` | reasoner |
| `audit` | auditor |
| `independent-review` | second-opinion |
| decompose / route / synthesize / owner dialogue | orchestrator — never delegated |

Which role may route which kind is a second, orthogonal binding — `role_task_kinds` in the
registry — under one invariant: a tier changes who *drafts*, never who *decides*.
**`independent-review` and `audit` are cross-cutting verification kinds**
(`cross_cutting_kinds`): routable from *any* role, because *when* they apply is a structural
trigger (a fan-out touched ≥2 zones, or a findings/options count floor), not the producing
role — the delegation advisory never flags them.

Two policies make the matrix bite: **delegation is the default** (every kind has a named
delegate — the question is "which row is this?", not "is it worth delegating?"), and the
**escalation ladder** (start at the cheapest adequate rung; move up one rung only on failure
signals: gates red twice, the delegate flags uncertainty, a contested fork emerges).

The registry records a **selection policy per vendor** (worker = lowest, reasoner = the
orchestrator's rung, orchestrator floor = a named alias or the highest) and, for a vendor whose
harness names its model families by stable aliases, that vendor's **committed harness ladder**
and its **auditor-only rung** — the rung above the ladder, bound to no other tier and used as
the auditor only on the owner's opt-in.
The ladder binds without further input, so every generated delegate carries a concrete model;
the registry owns the aliases, this document names none. An explicit `--available` list (which
must keep the ladder's order) replaces it for the local setup and is written only to gitignored
local config / generated harness files. Only a vendor with no committed ladder and no list falls
back to semantic labels, and warns that its delegates run on the orchestrator's model instead of
pretending those labels are real model ids. A SessionStart
hook displays the binding and a PreToolUse hook logs each delegation at zero token cost. The
static below-floor warning is a **weak prior**, not a gate: with the auditor on, the
whole-gate audit is the authoritative check on whether the session model was strong enough, so a
review/architect-dominant session may deliberately orchestrate below the top rung. Tiers change
who *drafts*, never who *decides* — owner verification stays with the owner, and a second opinion
is advisory input to it, not a sign-off. The second-opinion reviewer is chosen by model
*priors* (family), not by vendor, down the registry's `second_opinion_policy.ladder`; same-family
review runs only as a disclosed last resort, and `second_opinion.py --list` shows the ranked
chain and every skip. A pin may carry a reasoning effort, `carrier:model@effort`, for a carrier whose
registry row declares `efforts`.

## 11. Principles — the shape in seven lines

The named invariants behind the model, so a proposed change can be tested against them.
Each line is the index entry; the linked artifact owns the full statement.

1. **Leverage** — quality investment ∝ artifact leverage: the strongest model, the freshest
   context, and the closest owner check go where downstream error/evolution cost
   concentrates (§10).
2. **Enforced, not documented** — a rule that must always hold ships with a forcing
   function (a hook), because prose alone decays out of context
   ([README](README.md) — "the delegates are used, not just named"; the commit and analysis
   guards in [guardrails/_common.md](guardrails/_common.md)).
3. **Data over prose** — a binding contract lives as machine-checked data
   ([registry.json](tools/model_routing/registry.json), the sync/verify contracts);
   docs link the owner instead of restating it.
4. **Drafts vs decides** — a tier changes who *drafts*, never who *decides*: owner
   verification stays with the owner; audits and second opinions are advisory input to it
   (§10).
5. **Two budgets** — invest **tokens + owner attention** for effective outcomes over the
   relevant lifecycle, not minimum cost per step (Mission and priorities; §10). Both are
   finite; distinguish measured token use from attention proxies and unmeasured human
   effort rather than claiming one measures the other.
6. **Isolation by construction** — a delegate's limits are structural, not prompt trust:
   clean context (the auditor receives only a gate-pack) and tool-set rights (audit tiers
   hold no write tools) (§10; worked example: [examples/gate-anatomy.md](examples/gate-anatomy.md)).
7. **One owner per fact** — every table, flow, and rule has exactly one owning artifact;
   everything else links it, so change propagates instead of drifting
   ([guardrails/_common.md](guardrails/_common.md) § Documentation hygiene).
