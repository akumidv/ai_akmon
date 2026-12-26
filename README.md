# akmon

> **The anvil for AI-assisted development** — an enforced, versioned, LLM-agnostic
> standard on top of `AGENTS.md`.

The cross-project standard for **how an AI assistant helps develop, and helps use, each
project**. A consumer either mounts the repository at `_aitna/akmon/` or pins the
`akmon` package as a development dependency and runs it from there — with only the
guardrails and profiles its `AGENTS.md` imports materialized under `_aitna/.akmon/`
([ADR 0009](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0009-packaging-package-carrier-and-mount-modes.md)).
The package comes in two carriers of one tree: a Python wheel, and an npm package whose
JavaScript implementation lets a Node project run akmon with no Python at all
([ADR 0020](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0020-node-consumers-js-implementation.md)).
The standard is **LLM-agnostic** at the policy layer: plain Markdown/JSON that any assistant
or human can read. Enforcement depth remains vendor-specific, and the single entry point in
a consuming project is its root `AGENTS.md`. `akmon init`, `sync`, `verify`, `check`, `path`,
`hook` and `tool` are implemented for all four mount modes on Python, and on Node in package
mode and in the mounted modes of a record that names `ecosystem = "node"`; public PyPI and npm
publication are still pending (pin by git tag until then).

**New consumer? Run `akmon init`** (Quick start below) — it attaches akmon to a project.
Already attached? **[MODEL.md](MODEL.md)** is the operative rulebook.
[BOOTSTRAP.md](BOOTSTRAP.md) is the reference behind `init`: the judgment steps it leaves to
you, and the manual path when you would rather attach by hand.

## Mission

Better project outcomes through better human–agent collaboration: use the person's
knowledge and judgment where they matter, and let agents carry routine work with
appropriate models and verifiable results.

The [mission and priorities](MODEL.md#mission-and-priorities) put **human attention and
joint decision quality** alongside **token efficiency for quality**. Roles, delegates,
model routing, reusable skills, and hooks serve those outcomes; they are not the goal.
Truthful reports and decisions that can be challenged matter more than easy agreement.

This is an economic model of effective resource use, not simply saving resources.
More design time or stronger model reasoning can be worthwhile when it improves the
outcome or avoids larger implementation and rework costs. Evaluate the whole path to
the result, not the price of an isolated step.

Routing and governance mechanisms already exist. The fuller attention-aware interaction
protocol is [under design, with evaluation planned](https://github.com/akumidv/ai_akmon/blob/main/docs/design/attention-and-human-agent-collaboration.md),
not a claimed measured advantage over other products. The research preserves its
premises, alternatives, implementation plan, and conditions for reconsideration.

## Quick start

```bash
# until the first PyPI publish, run the CLI straight from the repository (uv required):
uvx --from git+https://github.com/akumidv/ai_akmon akmon init   # `uvx akmon init` after the publish
```

`init` picks the mount mode (`submodule` when the project is a git repo that can reach the
akmon repository, else `vendored`; `--mode vendored|subtree|package` to choose), mounts the
standard, creates the `_aitna/` layout, writes the `AGENTS.md` akmon block and the
`.akmon.toml` record, wires the vendor hooks and pointers (`sync`), initializes model
routing, and prints the two decisions it leaves to you — the archetype/guardrail
classification and the `[test].runner` pin. Then:

```bash
akmon verify --strict   # the contract check; also what CI should run, next to `akmon sync --check`
```

Later, `akmon update` moves the project to the newest akmon release (`--ref vX.Y.Z` for a specific
one) and realigns it; it never commits — [BOOTSTRAP](BOOTSTRAP.md) has the bump procedure it runs.

With `--mode package` there is no tree in the repo, so the pin lives in your manifest and
`init` cannot write it: add `akmon` to a **dev** group (never a runtime dependency) —
`"akmon @ git+https://github.com/akumidv/ai_akmon@vX.Y.Z"` until the first publish. `init`
exits 1 and `verify --strict` keeps failing until it is there, because nothing else attaches
the standard in that mode.

### Node project

A Node project pins the npm package and runs the JavaScript implementation; nothing needs
Python, in the project or in its CI:

```bash
npm install -D -E akmon            # pnpm add -D -E · yarn add -D -E · bun add -d --exact
npx akmon init                     # package mode, ecosystem = "node"
npx akmon verify --strict
```

`init` detects the package manager, records the project's own linters and type checker for
`akmon check` (oxlint with akmon's JavaScript/TypeScript rules when it has none), wires the hooks
to `node_modules/akmon/js/hooks/` and writes a CI workflow with no Python step. The npm package
ships from the first release after v0.3.0, and until it is on npm the pin is that release's git
tag. The Node path in full, the pin included: [BOOTSTRAP §G](BOOTSTRAP.md#g-node-project--the-npm-package).

## The simple idea

Attach one supported carrier — get a working discipline for AI-assisted development:

- **The owner decides with context.** Open questions stay in design/tasks; accepted
  commitments live in addressable thematic ADR blocks. Plans, rationale, and implementation
  evidence connect work to its purpose; agent advice does not replace owner acceptance.
- **One entry point.** The root `AGENTS.md` is the single source of guidance; thin
  generated pointers (`CLAUDE.md`, `GEMINI.md`, …) keep every assistant reading it.
- **Rules that bite.** The invariants ship as hooks (commit guard, delegation nudge,
  session-start reminders) — not prose that decays out of context.
- **The right model for each step.** Cheap models fan out on mechanical work; the
  strongest model concentrates on high-leverage analysis, design, and checks where an
  error would cost the most.
- **A learn loop.** A lesson paid for once, in one project, becomes a rule every
  project inherits on its next update.

That is everything needed to begin — [BOOTSTRAP.md](BOOTSTRAP.md) walks the attach.
The sections down to **[Advanced — the full model](#advanced--the-full-model)** stay at
this altitude; the machinery behind them can wait until the basics run.

## Why it exists

AI assistance can produce technically plausible work while missing the owner's intended
outcome, obscuring a limitation, or repeatedly asking the person to reconstruct context.
It can also spend an expensive model on routine mechanics, lose rules out of context,
duplicate facts into contradiction, and repeat lessons already learned elsewhere.

akmon is the counter-structure: **one versioned standard shared by all projects**, built
around the [mission's two priorities](MODEL.md#mission-and-priorities) and a small set of named invariants
([MODEL.md §11](MODEL.md#11-principles--the-shape-in-seven-lines)). In short: a rule that
must always hold ships with a forcing function (a hook), not just prose; a binding
contract lives as machine-checked data with exactly one owning artifact; the strongest
model concentrates at the decisions and checks where an error would cost the most; and assistants
only *draft* — the owner always *decides*. The goal is not more process or functionality
by itself, but better decisions and results at an explicit human and computational cost.

## Name & metaphor — the forge under Aitna

*The name states the purpose.* In the myth, the **Kyklōpes** (Cyclopes) work the **akmon**
(anvil) in the forge beneath **Aitna** (Mount Etna). This is that forge for software: the
shared **anvil** every project is hammered into shape on, worked by the assistant's delegates,
inside each project's own forge-workspace. The vocabulary maps one-to-one onto the system:

| myth (Greek) | in the system | name |
|--------------|---------------|------|
| **AItna** (Αἴτνη) — the volcano the forge sits under | each project's **dev-layer workspace** — the fire where the project is built; begins with **ai** | `_aitna/` |
| **akmon** (ἄκμων) — the AnvIl in the forge | this **shared standard/engine**, mounted inside the workspace | `akmon` / repo `ai_akmon`, at `_aitna/akmon/` |
| **Kyklōpes** (Κύκλωπες) — Zeus's smiths | the **delegates** — the `k-` prefix (`k_explorer`, `k_implementer`, …) | `k_*` (prefix kept) |

Containment is literal: the anvil sits **inside** the volcano-forge, exactly as `akmon/`
sits inside `_aitna/`; the `k-` prefix of the delegates reads as *Kyklōpes*, the myth gloss of the delegates only
([ADR 0027](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0027-names-of-agents-actors-roles-and-delegates.md)).

> The names are **locked** ([ADR 0008](https://github.com/akumidv/ai_akmon/blob/main/docs/adr/0008-mythological-naming-aitna-akmon-kyklopes.md)),
> and the on-disk rename is tracked as one migration release ([V1](https://github.com/akumidv/ai_akmon/blob/main/meta/TASKS.md)).

## Vendor support

akmon is LLM-agnostic by design: the `AGENTS.md` entry point and the generated vendor pointers
are universal, while hook-delivered mechanisms exist only where a harness offers them. How far
each mechanism actually reaches on each harness is recorded claim by claim in
[CAPABILITIES.md](CAPABILITIES.md), which answers six separate questions per claim — documented,
delivered, the exact route, the boundary effect, the crash posture, and the evidence behind it —
rather than compressing them into one mark. Two consequences are worth knowing before you attach:

- a harness that does not run hooks still gets the whole documentary contract, and nothing else;
- on Codex, wiring the hooks is not the same as having them run — host-side approval gates
  delivery, and the procedure for it is in [BOOTSTRAP](BOOTSTRAP.md) §A8, §E and §F.

Gemini CLI and Copilot carry no measured claim beyond the generated pointer; filling that in is
tracked as **N1** in [meta/TASKS.md](https://github.com/akumidv/ai_akmon/blob/main/meta/TASKS.md).


## What's in this repository

| Path | What it is |
|---|---|
| [MODEL.md](MODEL.md) | the operative model — axes, roles, tiers, principles; **the rulebook a consumer applies** |
| [BOOTSTRAP.md](BOOTSTRAP.md) | attach akmon to a project, or realign one |
| [ARCHETYPES.md](ARCHETYPES.md) | the archetype taxonomy + per-archetype USAGE/requirement checklists |
| [roles/](roles/) | the role definitions of the development agent: `review` · `architect` · `engineer` |
| [agents/](agents/) | the agent definitions: `development` · `learning` · `release` (the learning and release agents define their `learn` and `release` modes there) |
| [pipelines/](pipelines/) | how each role works: review-flow · design-flow · code-flow · pre-commit · release · tasks · knowledge-lookup · the learn loop |
| [guardrails/](guardrails/) | always-on hard rules for every project (`_common`) |
| [profiles/](profiles/) | always-on language and environment profiles (`python`, `python-stdlib`, `js`, `rust`), the checkable rules as standard linter configurations (`ruff.toml`, `oxlint.json`, `rust-lints.toml`), and opt-in domain rules (`quant`, …) |
| [skills/](skills/) | shared know-how any consuming project can use |
| [tools/](tools/) | executable mechanics: model routing (registry · init · gate-pack · coverage map · second opinion), tasks, release checks — run as `akmon tool <path>` |
| [hooks/](hooks/) | the forcing functions — vendor-wired session/pre-tool guards (commit guard, analysis guard, delegation log + nudge, model routing) — [hooks/README.md](hooks/README.md) |
| [bin/](bin/) | the launchers: `sync.py` — generates the thin vendor pointers · `verify.py` — validates the project contract (reports, never modifies) · `check.py` — runs the project's own checks |
| [common/](common/) | the shared stdlib-only utilities every carrier imports: project-root discovery · the finding envelope · the harness command map · the version-spelling rule |
| [js/](js/) | the JavaScript implementation a Node project runs — the same CLI, hooks and tools at mirrored paths, held to the Python by one shared set of behavior scenarios |
| [examples/](examples/) | worked, self-contained walkthroughs (start: [gate-anatomy.md](examples/gate-anatomy.md)) |
| [CHANGELOG.md](CHANGELOG.md) | the versioned change record — what a consumer's bump delta-checks against |
| [meta/](https://github.com/akumidv/ai_akmon/tree/main/meta) | akmon's **own** DEVELOP layer — a consumer never loads it |

## Life with a consuming project

Three movements, each defined once here and reused by every project:

1. **Attach** ([BOOTSTRAP.md](BOOTSTRAP.md)). Select a mounted or package carrier; classify
   the project's archetype and language; resolve its guardrails and profiles; create the LOCAL layout
   (`_aitna/{agents,skills,tools,memory}` + `TASKS.md`); write the akmon block into the
   project's `AGENTS.md` and the machine-readable integration record `.akmon.toml`; wire
   the hooks into vendor config; run `akmon sync` (generated pointers, hook wiring) and
   `akmon verify --strict` (contract check). The agent prepares everything — **the owner
   commits**.
2. **Stay current.** A project pins an akmon version; a bump is a **delta-check** against
   [CHANGELOG.md](CHANGELOG.md) — only `Breaking`/`migration` lines in the version window
   need action — then a realign. `akmon sync --check` + `akmon verify --strict` run in the
   project's CI, so pointer and contract drift fail before merge, not months later.
3. **Give back — the learn loop.** CAPTURE a session fact into `_aitna/memory/` → DISTILL
   recurring facts into a LOCAL skill/tool/requirement → PROMOTE what is general *and*
   proven into akmon via PR → PROPAGATE to every project on the next version update.
   Flow is one-way **up** ([MODEL.md §6](MODEL.md#6-the-learn-loop-how-the-standard-evolves)).

This is the whole point of the SHARED layer: a lesson paid for once, in one project,
becomes a rule every project inherits on its next bump.

---

## Advanced — the full model

Everything below is the complete operating model behind
[the simple idea](#the-simple-idea). Attaching akmon does not require it; return here
once the basics run and you want to see the machinery — or to change it.

### The model in four axes

Every artifact and every action classifies on **four independent axes** —
[MODEL.md](MODEL.md) owns the definitions; this is the orientation:

- **Layer** — *whom an artifact serves*: **SHARED** (this submodule — every project),
  **LOCAL** (`_aitna/{agents,skills,tools,memory}` — this project's own developer),
  **USAGE** (root `skills/` — a downstream consumer of what the project exposes).
  SHARED+LOCAL point inward (building the repo); USAGE points outward.
- **Role** — *who performs the work*: the DEVELOP triad **review** (analysis — assess
  what *is*) → **architect** (synthesis — design what *should be*) → **engineer**
  (realization — code and tests), the modes of the development agent; the release and
  learning agents work in `learn` and `release`. Each role is a definition here
  ([roles/](roles/), [agents/](agents/)) with its own pipeline
  ([pipelines/](pipelines/)); a project's agent works in it under a charter in
  `_aitna/agents/<agent>/`, which inherits the definition and adds only project specifics.
- **Archetype** — *what the project exposes outward* (`package` / `service` / `mcp` /
  `frontend` / …): chosen by the contract, not the language; decides whether a USAGE
  layer exists and its shape ([ARCHETYPES.md](ARCHETYPES.md)).
- **Actor** — *who drives a run*: a **developer**, an **autonomous** agent running alone in an
  isolated environment, or a **guided** non-developer whose key actions are explained and
  confirmed. Set when the run is launched and fixed for the whole run.

On top of the axes sit the always-on **[guardrails/](guardrails/)** (the universal floor,
applied automatically) and **[profiles/](profiles/)** — language and environment profiles
applied automatically, and domain profiles opted in only where the project has that
concern (`quant`, …).

### How a session runs — the model in one picture

One session = one **orchestrator** (the main assistant, on the session's own model) plus
the `k_*` delegates it hands work to. The orchestrator keeps only what cannot be delegated —
decompose, route, synthesize, owner dialogue — and hands every named **task kind** to the
delegate bound to it:

```
owner ──► orchestrator (session model)
            │   decompose · route · synthesize · owner dialogue
            │
            ├─► k_explorer / k_mechanic / k_validator   worker     cheapest adequate rung
            ├─► k_implementer                           worker     mid rung
            ├─► k_reasoner                              reasoner   the orchestrator's rung
            │         …results return; the orchestrator synthesizes…
            ├─► k_auditor  ─ clean context, gate-pack ─ auditor    maximal rung, always
            └─► second opinion                          different priors, opt-in
            │
owner ◄── synthesis + audit verdict + the items only the owner can verify
```

- **Routing is data.** The task-kind → tier matrix and the per-vendor selection policy live
  in [`tools/model_routing/registry.json`](tools/model_routing/registry.json) — the single
  owner; `init.py` binds tiers to locally available models and generates the `k_*` delegate
  definitions. Operative rules: [MODEL.md §10](MODEL.md#10-capability-tiers--model-routing).
- **Quality concentrates where leverage is highest.** Cheap models fan out to sweep and
  edit; the maximal model runs at a few low-token points — plan checks and the **gate
  audit**, where a clean-context `k_auditor` judges a whole gate's collected material
  against a yardstick. Worked, real example: [examples/gate-anatomy.md](examples/gate-anatomy.md).
- **Hooks keep it true at runtime.** SessionStart shows the binding; a PreToolUse hook logs
  every delegation at zero token cost; the delegation nudge pushes a drifting orchestrator
  back to the delegates; the commit guard holds D5 at the tool boundary. What each of those
  actually reaches, per harness, is in [CAPABILITIES.md](CAPABILITIES.md).

> **The delegates are used, not just named.** Delegation to the `k_*` delegates carries a forcing
> function, not just prose — because restating "delegate by task kind" did not stop the
> orchestrator from doing everything itself. A PreToolUse hook counts the orchestrator's own
> consecutive delegable calls (read/sweep, edit, shell) with no delegation and, past a
> threshold, nudges — then hard-asks — to hand the work to a delegate. How far that reaches on
> each harness is one row in [CAPABILITIES.md](CAPABILITIES.md).
> The delegates themselves are exempt (a `k_*` delegate has no delegation tool of its own).
> Mechanism + motivation: [model-routing §13](https://github.com/akumidv/ai_akmon/blob/main/docs/design/model-routing.md).

## akmon's own development

akmon's vision/constitution, decisions (ADRs), roadmap, backlog, design concepts, reviews,
and tests live under **[meta/](https://github.com/akumidv/ai_akmon/tree/main/meta)** — akmon's own DEVELOP layer. A consuming project
does **not** load it; the operative standard above is self-contained
([meta/CONCEPT.md](https://github.com/akumidv/ai_akmon/blob/main/meta/CONCEPT.md) holds the full rationale). Separation locked in meta
ADR 0003. **Working on akmon itself? Start there** — constitution first, then the ADRs and
[meta/TASKS.md](https://github.com/akumidv/ai_akmon/blob/main/meta/TASKS.md).

The dev bench is a **plain clone of this repo**: akmon is self-hosted, so a session opened
in the clone develops the standard under the standard. To validate a change against a real
consumer before tagging, point the consumer at the working copy — work directly in its
mounted submodule (it *is* a checkout of `ai_akmon`), or, for a `package`-mode uv consumer,
override the pin with a local editable install: `[tool.uv.sources] akmon = { path =
"../ai_akmon", editable = true }` in its `pyproject.toml` (or ephemerally
`uv pip install -e ../ai_akmon`, which lasts until the next `uv sync`); the wired hooks then
run straight out of the working copy, and `akmon sync` refreshes the imported guardrails
and profiles from it. When done, drop the override, or keep it and give CI a source of its own.

**Where a project takes akmon from is the project's choice**, and the checks work with each: a release tag; a branch
(`akmon @ git+https://github.com/akumidv/ai_akmon@main`, its commit held by `uv.lock`); a local checkout. A path
outside the repository does not exist in CI, and `akmon verify` says so. A project that keeps the local override
declares the git source in its dev group beside it and runs `uv run --no-sources-package akmon akmon …` in the
workflow, or clones akmon to that path in the job. A source that follows a branch needs a new `akmon sync` when the
branch changes the generated files.
 (This workflow lives here on purpose —
BOOTSTRAP is consumer-only: developing *with* akmon, never akmon itself.)
