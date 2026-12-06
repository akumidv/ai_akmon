# BOOTSTRAP — attaching akmon to a project

Instructions for the **agent** (Claude / Codex / Gemini) asked to attach or realign the
akmon layer in a project. Also carries **ready prompts for the user**.

> **`akmon init` does the mechanical half of this document**, in any of the four mount modes:
> the mount (§A1), the local layout (§A5), the `AGENTS.md` akmon block and the `.akmon.toml`
> record (§A6), the `.gitignore` entries (§A7), the hook wiring and vendor pointers via `sync`
> (§A8 + §A9), and model-routing init. It stops at the steps that need judgement — the
> archetype / guardrail classification (§A3–A4), the `[test].runner` pin (§A5), the root
> `skills/` a USAGE-exporting archetype needs — and prints each one as a next step, then
> leaves `verify --strict` and the commit to you (§A10, D5). It **never rewrites project
> text**: an `AGENTS.md` that already carries an akmon block, an existing `TASKS.md`, memory
> index or charter are left exactly as they are. Run it first (§B0); read the rest of §A as
> the reference behind what it wrote, or as the manual path when you would rather attach by
> hand. One exception is deliberate: `--mode subtree` prints the `git subtree add` command for
> you to run instead of running it, because that command *commits* (§A10).
> On a **Node project** `npx akmon init` does the same mechanical half in package mode, and
> `npx github:akumidv/ai_akmon#vX.Y.Z init --mode submodule` in a mounted one, with no Python
> anywhere (§G); the steps below hold, with the Node spellings §G names.

Source of rules: [README.md](README.md) (the four axes, the layer decision tree, the
learn loop) and [ARCHETYPES.md](ARCHETYPES.md) (archetypes + the guardrail/profile
map). Note: in a **mounted** mode akmon does **not** exist in the target project until step 1
— the shared layer lives only in the repo `ai_akmon` and must be cloned in first, and the
agent reads `README.md` only after that. In mode `package` the standard is never copied into
the repo at all: it is read from the installed package (`akmon path` prints its root, §F).

The submodule is the default **mount mode**; `vendored`, `subtree`, and the tree-less
`package` mode (akmon installed as a pinned dev dependency) are equally supported — see §F
for `package`, and `akmon init --mode <mode>` to choose one.

---

## A. What the agent does on attach

`_aitna/` below is the **default** dev-layer root. A project may relocate it by declaring the root in
a one-line `.aitna-root` file at the project root, holding a project-root-relative POSIX path (e.g.
`tools/ai`); `akmon init --aitna-root PATH` writes that file for a non-default root. akmon then
mounts at `<dev root>/akmon` and the tooling derives every path from it. Substitute the declared
root for `_aitna/` in the mount path and the steps below. No `.aitna-root` file → `_aitna`. The
former `AITNA_ROOT` environment variable no longer sets the root; `akmon verify` warns while it is set.

When the user asks "attach akmon", the agent:

1. **Attach the shared layer as a submodule** (mount path `<dev root>/akmon`, default
   `_aitna/akmon`, repo `ai_akmon` — skip if the prompt already ran it):
   ```bash
   git submodule add --name _aitna/akmon \
     https://github.com/akumidv/ai_akmon _aitna/akmon
   git submodule update --init --recursive
   ```
2. **Read** `_aitna/akmon/README.md` in full (now present).
3. **Classify the project** ([ARCHETYPES.md](ARCHETYPES.md)): pick the **archetype ID** by
   the contract it exposes and the **language**. Inspect `pyproject.toml` / `package.json` / `Cargo.toml`,
   any root `skills/`, the runtime entry points. Record the decision if a non-default
   language changes the contract.
4. **Resolve guardrails + profiles** from the map in [ARCHETYPES.md](ARCHETYPES.md): the
   common guardrail and the language profile are automatic (plus an environment profile for
   code that must run on a bare interpreter, e.g. hooks/bootstrap/install scripts);
   archetype-suggested domain profiles (`quant`, `crypto`, …) attach **only if the project
   has that concern** — confirm each. Result: a concrete list of links.
5. **Create the local layout** if missing:
   ```
   _aitna/agents/        _aitna/skills/   _aitna/tools/   _aitna/memory/   _aitna/TASKS.md
   ```
   and, if the archetype exports USAGE (e.g. `package`), the root `skills/`.

   **Where the project's own records go.** Decisions go to `docs/adr/` and living designs to
   `docs/design/`; the backlog, reviews, measurements and experiments stay in `_aitna/`. Create
   neither docs folder at attach: the first record creates its folder. If the project already keeps
   a decision log elsewhere (`docs/decisions`, `doc/adr`), keep it there and, once the path accessor
   ships, declare the path in `_aitna/.akmon.toml` instead of moving it.

   **Pin the test environment (`[test].runner`).** Some agent tooling needs Python with `pytest`
   (e.g. the akmon unit tests, or any future deps-bearing tool). **Use what the project already
   has; only build a venv when there is none.** Decide the runner once, here, and record it in the
   integration record (`[test].runner` in `<dev root>/.akmon.toml`, §C) so `release_check` uses
   it verbatim rather than guessing per-run — `uv` may be absent, and a Python project usually has
   its own manager:
   - **Python / mixed project** — it already supplies `pytest` through its own manager
     (poetry / pdm / pip-venv / conda / uv). **Do not build `_aitna/.venv`.** Pin that manager,
     e.g. `runner = "poetry run pytest"`, `runner = ".venv/bin/python -m pytest"`.
   - **Non-Python project** (no Python env at all) — provision a dedicated dev-layer venv at
     **`_aitna/.venv`** (LOCAL layer, *outside* the submodule so it survives a submodule
     re-checkout) and install the agent-tooling deps, then pin
     `runner = "_aitna/.venv/bin/python -m pytest"`. Build it with whatever is available:
     ```bash
     uv venv _aitna/.venv && uv pip install --python _aitna/.venv/bin/python pytest   # if uv present
     python3 -m venv _aitna/.venv && _aitna/.venv/bin/python -m pip install pytest     # stdlib fallback
     ```
     `python3 -m venv` needs the `venv`/`ensurepip` stdlib module (a *separate OS package*,
     `python3-venv`, often absent on a non-Python host) — install it first or the venv lands
     without `pip`. Add `_aitna/.venv/` to `.gitignore` (§D).

   Pin the runner as `<interpreter> -m pytest`, **not** a venv's `bin/pytest` console script — that
   script bakes an absolute-path shebang at creation and breaks if the venv is relocated. `pytest`
   is the only agent-tooling dep today (add more to the chosen env as tools acquire deps). The
   consumer's own contract checks (`sync.py --check`, `verify.py --strict`) are stdlib-only and
   never need any of this; the test env exists for *developing* the dev layer.
6. **Generate or update `AGENTS.md`** (§C template), preserving existing content. The
   akmon block records the archetype + language, the SHARED/LOCAL/USAGE declaration,
   the USAGE placement, and the **resolved guardrail/profile links** from step 4 (written
   out, so they aren't recomputed each session). This block *is* the prose attach record.

   **Write the machine-readable integration record** `<dev root>/.akmon.toml` (§C) — the
   version this project sits on, so a later bump can diff the CHANGELOG (see "Pull the latest
   shared layer"). `sync.py` cannot generate it (it is stdlib-only and cannot run `git`), so the
   agent writes it here, reading the version (tag-anchored, SHA-suffixed only between tags) from
   the submodule:
   ```bash
   git -C _aitna/akmon describe --tags        # → akmon_version
   ```
   On a **realign/bump** of an existing project, refresh `akmon_version` to the new `describe`
   value after the delta-check passes. **`last_realign` is not a copy of the pin** — it is a
   completion marker. `akmon init` advances it only after its sync and model-routing stages —
   and, in mode `package`, the dev-pin gate — have all succeeded, and running `init` writes both
   keys, so prefer it. On this manual path, write `last_realign` only once you have run
   `sync.py` and `tools/model_routing/init.py` yourself and both succeeded: the marker is a
   claim about what completed, and a value written ahead of that asserts an alignment no run
   performed (`verify` reads it as one).

   Then **generate/refresh the vendor pointers** (§C): for Claude Code write a `CLAUDE.md`
   that **imports** AGENTS.md via `@AGENTS.md` — Claude Code reads `CLAUDE.md`, and older
   releases do not load `AGENTS.md` on their own, so the import makes the canonical rules
   (including the always-on owner acceptance, commit ownership and "read `_aitna/memory/` at
   session start") present at session start instead of one hop behind a prose pointer.
7. **Update `.gitignore`** for secrets (see §D).
8. **Wire the hooks** ([`hooks/README.md`](hooks/README.md)) into vendor config, pointing
   at the akmon paths. `sync.py` keeps the supported project-local wiring current:
   - **Claude Code** — `.claude/settings.json`: commit guard, session-start agent,
     role-on-code, and analysis-guard.
   - **Codex** — `.codex/hooks.json`: session-start, role-on-code, and analysis-guard
     reminders. Codex project-local hooks require the project `.codex/` layer to be trusted
     and reviewed with `/hooks`.

   Guardrail logic lives once in `hooks/hook_core.py`; vendor files only adapt payload/output
   and wiring. The rules they back also live in `AGENTS.md` (§C), so assistants still follow
   the rules by reading the doc if a vendor has no hook surface.
9. **Run** `python3 _aitna/akmon/bin/sync.py --check`; if it reports stale generated
   pointers, run `python3 _aitna/akmon/bin/sync.py` and review the diff. Then run
   `python3 _aitna/akmon/bin/verify.py --strict` to validate the akmon project
   contract.
10. **Does NOT commit** — reports it is ready for review. `akmon init` holds the same line:
    the only index entry it writes is the one `git submodule add` creates for it, corrected to
    the ref it checked out, and only on the run that creates the submodule; moving an existing
    pin is a bump left unstaged for the owner. The owner commits `.gitmodules`,
    the akmon pin, hand-reviewed source docs (`AGENTS.md`, role/guardrail/pipeline docs),
    and the generated pointer files covered by §D.

Generated pointer files are committed because they are deterministic, thin entry points
that make a fresh clone usable by each assistant before any local regeneration step runs.
Add `python3 _aitna/akmon/bin/sync.py --check` and
`python3 _aitna/akmon/bin/verify.py --strict` to the project's CI/preflight checks so
pointer drift and structural contract drift fail before merge.

---

## B. Ready prompts for the user

### B0. Any project — the mechanized attach

```
Attach akmon to this project with the CLI, then finish the judgement steps:
  uvx --from git+https://github.com/akumidv/ai_akmon akmon init
(add `--mode package` for a dependency pin with no tree in the repo, `--mode vendored` for
an offline copy). Then classify the project per ARCHETYPES.md, check the language-profile
imports init wrote into the AGENTS.md akmon block (one per detected language; add a missing
one), pin `[test].runner` in <dev root>/.akmon.toml, and run `akmon verify --strict`.
Show the diff, do not commit.
```

For a Node project (§G):

```
Attach akmon to this Node project with the npm package, then finish the judgement steps:
  npm install -D -E akmon   (or the project's manager: pnpm add -D -E / yarn add -D -E / bun add -d --exact)
  npx akmon init
Then classify the project per ARCHETYPES.md, check the language-profile imports init wrote into
the AGENTS.md akmon block (one per detected language; add a missing one), pin `[test].runner` in
<dev root>/.akmon.toml to the project's own test command, and run `npx akmon verify --strict`.
Show the diff, do not commit.
```

The prompts below are the **manual** path — use them when the CLI is unavailable, or when a
project needs the attach done step by step.

### B1. New project

```
Attach akmon to this project.
First add the shared layer as a git submodule:
  git submodule add --name _aitna/akmon https://github.com/akumidv/ai_akmon _aitna/akmon
  git submodule update --init --recursive
Then read _aitna/akmon/BOOTSTRAP.md and follow section A (it points to README.md for
the model and ARCHETYPES.md for the archetype). Do not commit.
```

### B2. Existing project (already has AGENTS.md / CLAUDE.md)

```
Attach akmon without breaking the current docs.
First add the submodule:
  git submodule add --name _aitna/akmon https://github.com/akumidv/ai_akmon _aitna/akmon
  git submodule update --init --recursive
Then read _aitna/akmon/BOOTSTRAP.md and follow section A. Keep all existing AGENTS.md
content — add/update ONLY the akmon block (§C). Also ensure CLAUDE.md imports AGENTS.md
via `@AGENTS.md` (§C) so the always-on rules load at session start. Show the diff, do not commit.
```

---

## C. Section template for AGENTS.md

The agent inserts/updates this block in the project root `AGENTS.md`. Links are relative
to the project root.

```markdown
## Dev layer — akmon (developing the project)

This project uses the akmon dev layer. Model & notation:
[_aitna/akmon/README.md](_aitna/akmon/README.md).

- **Archetype / language:** `<package|service|mcp|frontend|job|platform|custom>` /
  `<python|js|mixed|other>` — owner `<name>`. Rules:
  [ARCHETYPES.md](_aitna/akmon/ARCHETYPES.md).
- **Layers (README §2):** SHARED = `_aitna/akmon/` · LOCAL =
  `_aitna/{skills,tools,memory,agents}/` · USAGE = root `skills/` (`<none>` if not
  exposed).
- **Agents:** the [development](_aitna/agents/development/README.md) charter — its roles are
  review, architect and engineer → roles: [akmon/roles/](_aitna/akmon/roles/) — and the
  [learning](_aitna/agents/learning/README.md) and
  [release](_aitna/agents/release/README.md) charters, one per agent. **Declare the active role**
  before doing work and restate it on switch (`🧭 role: <name> — <focus>`) — see
  [Role declaration](_aitna/akmon/roles/README.md#role-declaration-announce-the-active-role).
- **Delegation (always-on, direct — Codex does not expand nested `@` imports):** **delegation is the default:**
  for every non-trivial task, before the first repository sweep, edit, or test run, decompose the work and
  delegate every independent mechanical sub-step to available subagents without waiting for an owner
  prompt, keeping only decomposition, routing, synthesis and owner dialogue; skip only when the task is
  atomic or the harness exposes no subagents, and state the reason. **The work style** sets the rest:
  *delegating* also hands whole athla and higher-tier calls to delegates; *controlling* leaves stages to
  sessions the developer starts and recommends which higher-tier call, for what and why, with a
  delegate's brief in the developer's language.
- **Guardrails and profiles (always-on):** the common guardrail and the project's language
  profile are **imported** (not just linked) so their rules load at session start; akmon is
  the single owner — do not restate them here. Put each `@`-import on its own line,
  blank-line-separated.

@_aitna/akmon/guardrails/_common.md

  <!-- + the language profile per the ARCHETYPES map, and an environment profile where some
       code runs on one, on their own lines, e.g.
       @_aitna/akmon/profiles/python.md
       @_aitna/akmon/profiles/python-stdlib.md
       Only guardrails and language/environment profiles are imported (always-on).
       Roles/MODEL/pipelines stay links below (on-demand) — pulled when an agent enters a
       role or runs a pipeline, not every session. -->
- **Domain profiles (applied — opt-in by need):**
  <!-- only the profiles this project actually uses, e.g.
       - [quant](_aitna/akmon/profiles/quant.md) — numerics -->
- **Pipelines:** [pre-commit](_aitna/akmon/pipelines/pre-commit.md) (tests mandatory),
  [design-flow](_aitna/akmon/pipelines/design-flow.md),
  [code-flow](_aitna/akmon/pipelines/code-flow.md),
  [tasks](_aitna/akmon/pipelines/tasks.md) (backlog format),
  [memory-distill](_aitna/akmon/pipelines/memory-distill.md) +
  [learning](_aitna/akmon/pipelines/learning.md) (the learn loop).
- **Backlog:** [_aitna/TASKS.md](_aitna/TASKS.md) — index format per
  [tasks](_aitna/akmon/pipelines/tasks.md) (one line/task, detail by reference; done →
  `TASKS_ARCHIVE.md`). **Secrets:** from `.env` (gitignored).
```

For **Codex/Gemini**, the direct text in this AGENTS.md block is the operative surface.
Do not assume nested `@path` lines are expanded by either harness; load-bearing rules such as
delegation must be stated directly and verified. Claude Code's entry point is `CLAUDE.md`;
newer releases also load `AGENTS.md` on their own, older ones do not. So
`CLAUDE.md` must **import** AGENTS.md rather than just prose-point at it — otherwise the
always-on owner-acceptance and commit-ownership rules sit one hop behind a pointer the
agent may never follow in a session that jumps straight to a task:

```markdown
# CLAUDE.md

This project uses [AGENTS.md](AGENTS.md) as the single source of guidance for AI coding
agents (including Claude Code).

Claude Code reads `CLAUDE.md`; AGENTS.md is imported below so the canonical rules — including
owner acceptance and commit ownership — and "read `_aitna/memory/` at session start" are in
context from the start on every Claude Code version, whether or not it also loads `AGENTS.md`
on its own.

@AGENTS.md
```

Mechanically-enforced rules (e.g. D5 via the commit-guard hook, step 8) hold regardless;
the import covers the rules that rely on the agent having *read* them (owner acceptance,
memory). The `.claude/skills/` and `.agents/skills/` stubs also apply (written by `sync.py`).

### Integration record — `<dev root>/.akmon.toml`

The machine-readable companion to the AGENTS.md akmon block: the akmon **version** this
project was attached/realigned against, plus the pinned test environment. The agent writes it
(step 6); `verify.py` reads it; a bump diffs it against the CHANGELOG ("Pull the latest shared
layer"). **Committed, not gitignored** — it travels with the repo and shows in the bump diff.
TOML (read with Python 3.11+ `tomllib`; the narrow line parser remains a defensive fallback for
malformed records, not a supported pre-3.11 host):

```toml
akmon_version = "v0.2.0"        # `git -C _aitna/akmon describe --tags`
attached_archetype = "frontend/js" # archetype/language from the akmon block
last_realign = "v0.2.0"            # after sync + routing init + the package dev-pin gate succeed

[test]
runner = "poetry run pytest"       # optional — the test env pinned at attach (§A5); release_check uses it verbatim

[check]                            # what `akmon check` runs — the project's own commands
ruff = "poetry run ruff check {files}"

[git]
default_branch = "develop"         # optional — the project's default branch, read by the guard hooks and by `spec`
```

`[check]` names the project's checks — its linter, its type checker, anything it runs — and
`akmon check` runs them, passing their output through; `{files}` becomes the project (`.`) or,
under `--changed`, the changed files. `akmon init` writes it once: the project's own ruff,
flake8, pylint or mypy when it is configured for them, otherwise — offered, `--checks` to decide —
ruff with akmon's Python rules through a standard `extend` of `profiles/ruff.toml` in the
project's ruff configuration. Edit it freely afterwards; a realign never rewrites it.

`[git] default_branch` is the project's default branch. The commit/push guard hooks add it to
`main` and `master` (it only widens what they protect, never narrows it); `spec` takes it as the
default target. A missing, empty or non-string value leaves the hooks on `main` and `master`.

`akmon_version` comes from `git describe --tags`: **the tag is the anchor**. Describe appends
`-N-gSHA` on its own when the submodule sits *between* tags, so the commit hash rides along only
when it adds information — there is no separate pin field to keep in sync, and no chicken-and-egg
(the version is recorded *after* the submodule is on the target commit, when the tag/SHA exist).

`[test].runner` is **optional**: when present, `release_check` runs it verbatim (append the test
path) instead of discovering one; when absent it falls back to discovery (dev venv → system
pytest → uv). Pin it as `<interpreter> -m pytest` or a manager invocation (`poetry run pytest`),
never a venv `bin/pytest` console script (stale-shebang on relocation).

It lives in the LOCAL layer (`<dev root>/`, **outside** the submodule) so it survives a
submodule re-checkout, and is **not** linked from AGENTS.md — so it stays out of context during
development and is read only at attach/verify/bump time.

---

## D. .gitignore (project root)

```
# secrets
*.env
!*.env.example

# dev-layer venv (provisioned only when the project has no Python environment)
_aitna/.venv/

# local layer (machine state), ergons, worktrees and scratch — never committed
_aitna/.local/
_aitna/.ergon/
.worktrees/
.tmp/

# akmon model routing — per-user/per-session artifacts (never committed)
.claude/model-routing.local.json
.claude/model-routing.log
.claude/second-opinion/
.codex/second-opinion/
.qwen/second-opinion/
.opencode/second-opinion/
.pi/second-opinion/
.claude/agents/k_*.md
```

`init` writes these lines, appending only those the `.gitignore` lacks (`init.json`
`gitignore_lines`). A Node project gets `gitignore_lines_node` instead: the same block with
`node_modules/` under `# Node dependencies` in place of the venv entry. `.claude/agents/k_*.md`
is generated per user — its `model:` follows the local orchestrator and the model-routing hook
rewrites it — so tracking it would churn.

`_aitna/memory/` is **committed** (shared project memory). `_aitna/akmon/` is the
submodule. `_aitna/.venv/` (if provisioned) is **local-only** — a per-checkout dev tool
environment, never committed. `_aitna/.local/` and `_aitna/.ergon/` are **local-only** for the same
reason: machine state lives in the first, and each piece of work (its plan, park note, resume prompt,
briefs, evidence and probes) in one ergon folder of the second, and no tracked file links into
either. `.worktrees/` holds the linked worktrees of parallel athlos, and `.tmp/` holds raw material
read once. Anything meant to *stay* is not local material — a decision goes to an ADR block,
a design to `design/`, remaining work to `TASKS.md`.

**Generated pointer commit policy.** Files written by
`python3 _aitna/akmon/bin/sync.py` are deterministic pointers, not sources of truth.
They are still **committed** so every assistant sees the same entry points on a fresh
clone:

- `CLAUDE.md`
- `GEMINI.md`
- `.codex/README.md`
- `.codex/hooks.json` (project hook wiring only)
- `.github/copilot-instructions.md`
- `.claude/settings.json` (project hook wiring only)
- `.claude/skills/*/SKILL.md` and `.agents/skills/*/SKILL.md` stubs

Do **not** commit vendor-local state or secrets: `.claude/settings.local.json`, caches,
logs, credentials, and real `.env` files stay local/gitignored. `AGENTS.md` is not
generated by `sync.py`; it remains a hand-reviewed source document.

**CI/preflight check.** A akmon-consuming project should run:

```bash
python3 _aitna/akmon/bin/sync.py --check
python3 _aitna/akmon/bin/verify.py --strict
```

Both commands are stdlib-only and can run immediately after checkout, before dependency
installation. `sync.py --check` exits non-zero when generated pointers are stale or
missing; `verify.py --strict` validates the wider akmon structure and treats warnings
as failures for CI. A Node project runs `npx akmon sync --check` and
`npx akmon verify --strict` after its dependency install instead (§G), since the commands
come from `node_modules/akmon`; a Node project attached in a mounted mode runs
`node _aitna/akmon/js/akmon/cli.mjs sync --check` and `… verify --strict` from the mount.

---

## E. Submodule lifecycle (repo: `ai_akmon`, mount `_aitna/akmon`)

### Clone a project that already has it
```bash
git clone --recurse-submodules <project-url>
# or after a plain clone:
git submodule update --init --recursive
```

### Pull the latest shared layer into a project
This is the consumer side of the [release](agents/release.md) cycle; the bump itself is a release
**subject** ("akmon pin bump").

**Delta-check first (what to verify, not where it is stored).** The delta-check is a *procedure*,
not stored data — it computes a version window and reads the changes from the CHANGELOG; it never
keeps its own copy of them (the CHANGELOG is the single owner of "what changed"):
1. `from` = `last_realign` in `<dev root>/.akmon.toml` — the version the project was last
   *aligned* to. Not `akmon_version`: that key records the pin, and in mode `package` `sync`
   restamps it with the installed version on every run, so it stops anchoring the window the
   moment you sync.
2. `to` = `git -C _aitna/akmon describe --tags` after `git submodule update --remote` — the target.
3. In [CHANGELOG.md](CHANGELOG.md), read only the version sections in the window `(from, to]`
   (`v0.x.y`: a bumped `x` is breaking). Everything `≤ from` is already applied; skip it.
4. Each **`Breaking`/`migration`** line in that window is a **checklist item** — verify the project
   satisfies it (e.g. a new required file, a renamed path, a changed contract). `Added`/`Fixed`
   lines need no action.
5. Realign by running `akmon init`: it re-runs `sync` and the model-routing init, records
   `akmon_version` from the mount's own `describe`, and advances `last_realign` only after both
   stages succeed — so it writes both keys and you write neither. Refresh the hand-owned akmon block in
   `AGENTS.md` yourself — `init` preserves it rather than rewriting it. A mounted project need
   not have the package installed: run the CLI through `uvx`, pinned at the version the mount
   now sits on. Whichever way it is launched, `init` dispatches the work to the **mount** — the
   pin governs, and a CLI newer than the mount says so in one line — so the mount stays the
   tree that runs.
6. If `sync` reports that `AGENTS.md` imports a file that moved, replace that import line with
   the one the error names (today: `guardrails/python.md` → `profiles/python.md`).

**One command runs the mechanical steps: `akmon update`** (where akmon is not installed:
`uvx --from git+https://github.com/akumidv/ai_akmon akmon update`). It moves the pin to the newest
release tag the way this project's mount mode keeps it — `--ref <tag>` picks a specific one, and an
older tag is a rollback it announces; without `--ref` it never moves the pin back — then runs
`akmon init` from that release, `sync --check` and `verify --strict`. It never commits: it prints
the CHANGELOG window to read (step 3), what to stage, and the Codex `/hooks` step. Mode `package`
needs uv (`uv add` moves the pin in its dependency group), mode `vendored` needs uvx (the target
release's own `init` re-copies the tree), and mode `subtree` gets the `git subtree pull` printed,
because that command commits. The commands below are what it runs.
```bash
git submodule update --remote _aitna/akmon
uvx --from git+https://github.com/akumidv/ai_akmon@<to> akmon init   # or: akmon init
python3 _aitna/akmon/bin/sync.py --check  # confirm no pointer drift
python3 _aitna/akmon/bin/verify.py --strict
# Codex only: open /hooks and review/trust changed project-local hooks after .codex/hooks.json changes
git add _aitna/akmon CLAUDE.md GEMINI.md .codex .github/copilot-instructions.md .claude/settings.json .claude/skills .agents/skills
git commit -m "bump akmon"             # owner commits if the pin/pointers moved
```
In **mode `package`** the same procedure runs without the submodule step, and `to` is the
installed version rather than a `git describe`:

```bash
uv lock --upgrade-package akmon && uv sync   # bump the dev pin
akmon init                                   # realign to it — see below
akmon sync                                   # refresh generated pointers + guardrails/profiles
akmon sync --check                           # confirm no drift
akmon verify --strict
# Codex only: open /hooks and review/trust changed project-local hooks after .codex/hooks.json changes
```

**`akmon init` is part of a bump, not only of an attach — in every mount mode.** Installing or
updating the pin is not aligning to it. `sync` owns the generated pointers, vendor wiring and imported guardrails and profiles, and in
mode `package` restamps `akmon_version`; `init` runs that sync, then reinitializes the model-routing binding, and advances
`last_realign` only after both stages and the package-pin gate succeed. A release that moves the
routing registry invalidates its binding by `registry_hash`, which `sync` cannot rebind. An existing AGENTS.md
akmon block and existing CI workflows are hand-owned: `init` leaves them untouched, checks or
reports the applicable manual next steps, and never treats rewriting them as part of realign.
Re-running `init` is therefore safe. A skipped `init` is caught only where something moves the
recorded pin. In mode `package`, `sync` restamps `akmon_version` with the installed version, so a
sync without a realign leaves the record ahead of `last_realign` and `akmon verify` fails with
`attach.realign`. In the mounted modes nothing restamps the pin — `git submodule update --remote`
moves the mount and leaves the record where it was — so a skipped `init` leaves both keys agreeing
on the old version and `verify` cannot see it; there the procedure above is the only guard.

A realign needs no network: on a project that already has `<dev root>/.akmon.toml`, `init` takes
the version it names in links and pin instructions from the installed package. Only a **first**
attach in mode `package` without `--ref` asks the akmon repository for its latest release tag
(`git ls-remote`, so it needs network access to GitHub) and stops with exit 2 when it cannot
reach it — pass `--ref <tag>` to attach offline.

Do not skip `akmon sync` either, on the grounds that "nothing is materialized any more": the
guardrails and profiles your `AGENTS.md` imports are, and a bump that changed one leaves the repository
holding the previous release's rules while the hooks already run the new ones. A session started
in that state says so at SessionStart and asks for exactly this — but the first session to notice
has already loaded the stale text.

**Record the bump** in the consuming project (a `_aitna/TASKS_ARCHIVE.md` line or the project's
own changelog) — the **downstream bump record** lives in the consumer, not in akmon's notes.

### Edit the shared layer itself (changes go to ai_akmon)
Edits **inside** `_aitna/akmon/` belong to the `ai_akmon` repo. Commit + push there,
then bump the pin in each consuming project. This is the **PROMOTE/PROPAGATE** end of the
learn loop ([learning](pipelines/learning.md)).

### Promote a local asset to shared
Move it from `_aitna/{skills,tools}/` into `_aitna/akmon/{skills,tools}/` (or a
role/guardrail/profile into the matching akmon dir), commit + push in `ai_akmon`,
then bump the pin in consuming projects. Apply the **promotion test** first: general *and*
proven (see [learning](pipelines/learning.md)).

---

## F. Mount mode `package` — no standard tree in the repo

> **Status:** implemented — `akmon init --mode package` attaches it, `akmon sync`
> materializes it, `akmon verify --strict` checks it. Public PyPI publication is still
> pending, so the pin is a git tag (`akmon @ git+https://github.com/akumidv/ai_akmon@vX.Y.Z`)
> until then. The decision record and mechanics live in the standard's own development tree
> (linked from [README.md](README.md), the deliberate bridge).

Alongside the mounted modes (`submodule` — this document's default — plus `vendored` and
`subtree`), akmon installs as an ordinary dev dependency, with **no tree at
`<dev root>/akmon`**:

- The consumer pins akmon in its manifest's **dev group** (never a runtime dep) — a
  git-tag pin `akmon @ git+https://github.com/akumidv/ai_akmon@vX.Y.Z` until the first
  PyPI publish, the `akmon` PyPI package after. `akmon init --mode package` does not edit
  the manifest (it cannot know every dialect); it checks for the pin, prints the exact line
  when it is missing, and **exits 1** — package mode mounts no tree, so that declaration
  *is* the mount, and an attach without it leaves a project where no `akmon` command can
  resolve. `verify --strict` reports it for as long as it is missing, and reports a pin in
  the wrong class (runtime dependency or extra) as an error. A version bump is then an
  ordinary dependency bump, delta-checked against [CHANGELOG.md](CHANGELOG.md) as usual.
- **The hooks run from the installed package.** The generated vendor wiring calls
  `"<project-root>/.venv/bin/akmon" hook <name>`, so nothing executable is copied into the
  repository. That is why mode `package` needs the virtualenv **inside the project root**: the
  wiring is a committed file every developer runs, and an absolute path to one person's venv
  breaks silently for everyone else — a hook command whose executable is missing produces no
  error you will see. `akmon verify` reports it (`hooks.launcher`) until the pin is installed.
- `akmon sync` materializes into `<dev root>/.akmon/guardrails/` and
  `<dev root>/.akmon/profiles/` the guardrail and profile files your `AGENTS.md` actually
  `@`-imports. Those cannot be reached through the package, because `AGENTS.md` is committed
  and the only path from it into the package carries the venv's Python version
  (`.venv/lib/python3.14/site-packages/…`) — and an `@`-import that does not resolve says
  nothing at all, in any harness. The copies are banner-marked and drift-checked by
  `sync --check`, and SessionStart warns when a bump has moved the standard past them (run
  `akmon sync`, then start a new session — the `@`-import is expanded once, at session start);
  importing a file akmon does not ship is a `sync` error, not a silent skip. A ruff
  configuration of the project that `extend`s akmon's rules (`profiles/ruff.toml`) gets the same:
  `sync` materializes the file at `<dev root>/.akmon/profiles/ruff.toml` and keeps it fresh.
- If `sync` reports that `AGENTS.md` imports a file that moved, replace that import line with
  the one the error names (today: `guardrails/python.md` → `profiles/python.md`).
- Everything else (MODEL.md, roles, pipelines, skills) is read from the installed
  package's embedded tree — `akmon path` prints its root; consumer docs link the standard
  by GitHub-tag URL instead of relative mount paths.
- `.akmon.toml` records `mount = "package"`; the CLI and the standard share one version
  cut from the release tag, so there is **no version skew by construction**.
- Checked in: `_aitna/{local assets}` + `_aitna/.akmon/guardrails/` +
  `_aitna/.akmon/profiles/` + `.akmon.toml` — no 90-file tree. A version-number-only change
  does not rewrite the guardrails; a bump that changes an imported guardrail or generated
  vendor pointer changes that checked-in file through `sync`, but never rewrites a copied
  executable surface. Consumer CI runs
  `uv run akmon sync --check` and
  `uv run akmon verify --strict`; the standard's own self-tests stay in ai_akmon's CI.
- **Codex only, after every bump:** the bump re-runs `akmon sync`, so `.codex/hooks.json`
  may change — and any change to an approved entry, *including a `matcher` the commands do
  not touch*, voids that group's host approval. Measured on codex-cli 0.149.1: such entries
  keep reporting `enabled: true`, run nothing, and say nothing. Review and re-approve them
  with `/hooks` after every bump; no akmon check reports this state.

---

## G. Node project — the npm package

A Node project attaches in mode `package` through the npm carrier and runs akmon's JavaScript
implementation: the CLI, the hooks and the tools come from `node_modules/akmon`, and nothing in
the project or its CI needs Python. Everything in §F holds, with these Node spellings.

- **Pin first, then attach.** akmon is a **dev** dependency at an exact version, through the
  project's own manager: `npm install -D -E akmon` (`pnpm add -D -E akmon`, `yarn add -D -E akmon`,
  `bun add -d --exact akmon`). Then `npx akmon init` (`pnpm exec`, `yarn`, `bunx` likewise).
  `init` serves only mode `package` here, probes no repository, and exits 1 while
  `devDependencies` has no akmon pin. `verify` reports a pin in `dependencies`,
  `optionalDependencies` or `peerDependencies` as an error, and a range, dist-tag, `workspace:`,
  `file:` or URL pin as a warning (`package.dev-pin`), because two installs of such a pin can
  resolve different versions. The npm package ships from the first release after v0.3.0 (no
  earlier tag carries it), and until it is on npm there is no registry version to pin:
  `npm install -D github:akumidv/ai_akmon#vX.Y.Z` at that release or later installs and runs, and `package.dev-pin`
  accepts a git dependency at a release tag `#vX.Y.Z` as exact; a branch, a `#semver:` range or
  a commit still warns.
- **What `init` writes.** `.akmon.toml` with `mount = "package"` and `ecosystem = "node"`; the
  Node variant of the `AGENTS.md` akmon block (links to the standard by GitHub tag URL, as in §F);
  `.gitignore` entries with `node_modules/` and no dev-layer venv; the hook wiring and vendor
  pointers via `sync`; model-routing init; and, unless `--no-ci`, `.github/workflows/akmon.yml`:
  `setup-node` (or `setup-bun`), the project's install, then `akmon sync --check` and
  `akmon verify --strict` through the manager. The manager is read from `packageManager` in
  `package.json`, else the lockfile, else npm.
- **The hooks run from `node_modules`.** The generated wiring reads
  `node "$CLAUDE_PROJECT_DIR/node_modules/akmon/js/hooks/<hook>.mjs"` (Codex:
  `…/codex-hook.mjs <advisory>`). `verify` reports `hooks.launcher` as an error when that path
  cannot exist: Yarn Plug'n'Play (no `node_modules`), akmon hoisted into an ancestor directory
  (a workspace root above the project), or no install at all.
- **Checks.** `init` records the project's own ESLint, Biome, oxlint, Prettier and `tsc` under
  `[check]` through the manager's run prefix; `tsc` runs as `tsc --noEmit -p .`, without
  `{files}`. A project with none gets `--checks akmon` by default: an `.oxlintrc.json` that
  `extends` `./node_modules/akmon/profiles/oxlint.json`, with `env` `browser` and `node`. Narrow
  that `env` to where the code runs — `extends` does not carry `env`, so it is the project's own
  setting. An `.oxlintrc.json` the project already has is never edited; `init` names the
  `extends` line it lacks. `--checks own|akmon|none` overrides the default.
- **`[test].runner`** is the project's own test command (`npm test`, `pnpm test`, …); there is no
  dev-layer venv to build (§A5).
- **Tools** run as `npx akmon tool <path>` (e.g. `npx akmon tool tasks/archive --help`), the same
  paths as `akmon tool` on Python. The tools are also importable modules through the package's
  `exports` (`akmon/tools/model_routing/init`, …).
- **Bump.** `npx akmon update` moves the pin with the manager's own exact-version command to the
  newest release (`--ref vX.Y.Z` for a specific one; an older one is a rollback it announces),
  then runs `init`, `sync --check` and `verify --strict`, and never commits; for a manager it does
  not know it prints the command instead. It asks the npm registry for the newest version, so
  until the first publish move the git-tag pin by hand and run `npx akmon init`. The Codex
  `/hooks` re-approval of §F applies after every bump.
- **One implementation per record.** The Python CLI refuses a record with `ecosystem = "node"`
  (exit 2, naming the command to run: `npx akmon` in package mode, the mount's
  `node _aitna/akmon/js/akmon/cli.mjs` in a mounted one), and the JavaScript CLI refuses a record
  that does not name `ecosystem = "node"` the same way. A Node attach cannot yet be moved back to
  a Python one through `akmon init`.
- **A mounted Node attach.** A Node repository can also take the standard as a `submodule`,
  `vendored` or `subtree` mount and still need no Python: the record names `ecosystem = "node"`,
  the CLI runs from the mount as `node _aitna/akmon/js/akmon/cli.mjs …`, and the hooks as
  `node "$CLAUDE_PROJECT_DIR/_aitna/akmon/js/hooks/<hook>.mjs"`. The first attach runs the
  JavaScript `init` straight from the akmon repository:
  `npx github:akumidv/ai_akmon#vX.Y.Z init --mode submodule` (`--mode vendored` likewise;
  `--mode subtree` prints the `git subtree add` to run, as in §A). A repository with
  `package.json` and no Python files is a Node one — Python files being a `pyproject.toml`,
  `setup.py`, `setup.cfg`, `requirements*.txt`, `Pipfile`, `uv.lock` or `poetry.lock` at the root,
  or a `*.py` file git tracks outside `_aitna/` and `node_modules` (outside a git work tree, one a
  walk finds there, skipping dot-directories); a mixed
  repository stays Python unless `--ecosystem node` is given, and the Python `akmon init` hands a
  Node repository's first mounted attach over to this command (exit 2) unless it is given
  `--ecosystem python`. `init` offers, and never writes, a `package.json` script
  `"akmon": "node _aitna/akmon/js/akmon/cli.mjs"`; `update` fetches and realigns a submodule and
  prints the commands for `subtree` and `vendored`, as in §E.

### Moving a Python mount to Node

A Node repository whose mount runs on the Python implementation (`akmon verify` names it,
`attach.mount-ecosystem`) moves to the JavaScript one with an explicit `init --ecosystem node`;
there is no move back.

The switch needs a mount or CLI at this release or later.

- **Submodule or subtree:** update the mount to this release or later first — a submodule with
  `git -C <dev root>/akmon fetch --tags && git -C <dev root>/akmon checkout <tag>`, a subtree
  with `git subtree pull --prefix <dev root>/akmon <repo> <tag> --squash` — then run
  `node <dev root>/akmon/js/akmon/cli.mjs init --ecosystem node` (a subtree also takes
  `--ref <tag>`, the ref merged into the mount). A mount that predates the switch is refused
  before anything is written, and the refusal names both commands.
- **Vendored:** `npx github:akumidv/ai_akmon#<tag> init --ecosystem node`, with `<tag>` this
  release or later — the newer of the release the record names and the running one, which is
  what every printed switch command names; network access is required. A copy the Python
  implementation vendored lacks the data the JavaScript CLI reads, and this `init` vendors it
  again whole.

`init` rewrites the record and the hook wiring, decides `[check]` again only when it holds
exactly akmon's ruff default, and never deletes `ruff.toml`. Then: re-approve the rewritten Codex
hooks with `/hooks` (the §F rule — a changed entry runs nothing until re-approved), review
`[check]` in `<dev root>/.akmon.toml` — when it is empty,
`node <dev root>/akmon/js/akmon/cli.mjs init --checks own` detects the project's JavaScript
checks, since an explicit `--checks` decides an empty table again — and remove `ruff.toml` if a
closing step names it.
