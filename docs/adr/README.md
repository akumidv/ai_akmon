# Decisions — akmon ADRs

Architecture Decision Records for the **akmon standard itself** (SHARED — they travel with
the submodule into every consuming project). This is the standard's analogue of a project's
`docs/adr/`: a consuming project records its *own* domain/architecture ADRs there, and
inherits akmon's ADRs here.

Conventions ([design-flow](../../pipelines/design-flow.md) · [tasks](../../pipelines/tasks.md) §No dates):

- One ADR = one cohesive topic. Independently replaceable choices inside it are addressable
  decision blocks with a stable `Decision-ID: ADR-NNNN/DNN`.
- **Numbered, not dated** — `NNNN-kebab-title.md`; the commit history is the timeline.
- Write an ADR only for a **locked, non-trivial** decision (the architect role gate). In-progress
  thinking stays in `design/` until the owner accepts a clearly bounded semantic scope.
- ADR status is `Accepted` or `Superseded`. Implementation progress and versioned evidence live in
  tasks and reviews/measurements, not in ADR status.
- A material change creates a new replacing block or ADR and names what it supersedes. Editorial
  correction does not manufacture another acceptance event.
- `Legacy-ID: D2-N` is a unique compatibility alias for pre-cutover lookup, not a status field.

## Index

- [0001 — Release/versioning standard and the release/learn roles](0001-release-and-roles-model.md)
  — release as a subject-parameterized DEVELOP role, `learn` extracted as a sibling, two-mode
  release cycle, `v0.x.y`, and subject relativity of the Layer axis. Resolves ROADMAP O2.
- [0002 — Typed task-id convention](0002-task-id-convention.md) — task ids carry a type letter
  (A architecture/design · C code · L learning · V release) + number, role derived; optional
  `[#issue]` GitHub link; legacy `T#` grandfathered.
- [0003 — Role triad and develop/use separation](0003-role-triad-and-develop-use-separation.md)
  — review/architect/engineer as analysis/synthesis/implementation; akmon DEVELOP vs USE
  separation; adds task letter N (analysis/review), amending 0002.
- [0004 — Model routing: capability tiers, task-kind matrix, ladder binding](0004-model-routing-capability-tiers.md)
  — vendor-neutral tiers; task-kind→tier matrix as registry data (delegation by default,
  escalate-on-signal); ranked alias ladder with binding computed from the orchestrating model;
  init tool + SessionStart/delegation-log hooks; orchestrator display + weak-orchestrator
  warning; second-opinion advisory, never replacing owner verification.
- [0005 — Synthesizer gate audit, dynamic reasoner, plan-draft, role routing rights](0005-synthesizer-gate-audit-and-role-routing.md)
  — pinned-max `synthesizer` tier + `k-synthesizer` (clean-context whole-material audit at
  gates, level verdict); reasoner goes dynamic (orchestrator rung + per-kind floors);
  second-opinion = model diversity ladder; `plan-draft` row + pre-fan-out plan check;
  gate-pack protocol; `role_task_kinds` routing rights; owner-attention budget. Extends 0004.
- [0006 — Transcript-driven orchestrator detection, corridor warning, context pressure](0006-orchestrator-detection-corridor-context-pressure.md)
  — orchestrator detected from the session transcript (never chosen), subagents follow a
  mid-session `/model` switch; generated `k-*` defs gitignored + regenerated (revises 0004);
  floor warning becomes a named-floor corridor (`opus ≤ orchestrator < top`, silent collapse
  when the ladder tops out at the floor); owner-facing warnings dual-channel
  (`systemMessage` + context); context-pressure detection from transcript `usage`.
  Extends 0004/0005.
- [0007 — D2 ledger: mechanical tracking of owner-verification points](0007-d2-ledger.md)
  — **Superseded historical record** of the former ledger, reminder, counter and
  `pending → approved → verified` lifecycle; replaced by 0016.
- [0008 — Mythological naming: `_aitna` / `akmon` / Kyklōpes](0008-mythological-naming-aitna-akmon-kyklopes.md)
  — seats the whole system in one myth cluster (Hephaestus's forge beneath Etna): the workspace
  `_aitna/` → `_aitna/` (the volcano-forge, begins with **ai**), the standard `keystone` → `akmon`
  (the anvil, mounted `_aitna/akmon/`), the `k-*` subagents re-read as *Kyklōpes* (prefix kept, no
  migration). Containment (anvil inside volcano = `akmon/` inside `_aitna/`) fixes the mapping;
  reservoir for future entities (keraunos, Hephaistos, …). Supersedes V1's English `anvil`; execution
  in V1. Grandfathers older ADRs.
- [0009 — Packaging: the `akmon` package as carrier, four mount modes incl. `package`](0009-packaging-package-carrier-and-mount-modes.md)
  — one distribution (thin CLI + full tree as package data, hatchling, zero runtime deps, floor
  Python 3.12 as amended by [ADR 0009 D04](0009-packaging-package-carrier-and-mount-modes.md#d04--python-floor-and-manifest-pin-semantics) and C122,
  PyPI name `akmon`); mount modes `submodule|vendored|subtree|package`; `package` = dev-group pin,
  no tree in the repo, no skew by construction; as amended by C77 it runs the hooks out of the
  installed package via `akmon hook` and materializes only the guardrails `AGENTS.md` imports;
  init pins the latest tag (`--ref` to override); V1 sweep before first
  publish. Pilot: alphavar.
- [0011 — Agent name notation: `k_*`, one notation for every vendor](0011-agent-name-notation-k-underscore.md)
  — A12 lock: the six generated delegates rename `k-*` → `k_*`, forced by codex's `agent_name` rule
  (lowercase, digits, underscores only) and verified legal on Claude Code before deciding; the ADR 0008
  prefix and its *Kyklōpes* reading survive. Historical records keep the hyphen. Migration ships with it
  (`obsolete_agent_files` prunes stale generated defs on init/rebind); C46 still owns the general
  mechanism — this removes one instance, not the class.
- [0012 — Stage 1 contracts and vocabulary](0012-stage1-contracts-and-vocabulary.md) — the stable
  half of the A12 stage-1 lock: one shared finding envelope (`severity · code · message · target ·
  fix`, no `level` alias, one canonical serializer, public JSON only at `akmon status`, retired
  codes recorded so they cannot be reused), stable
  dotted **policy IDs** joining guardrail prose to `hook_core.*_result` docstrings in both
  directions with the initial seven-callable table pinned as callable↔ID pairs; explicit generated
  ownership modes; two-scope always-loaded caps; a top-level six-axis capability matrix; one
  versioned owner for vendor tool and matcher names; one versioned dispatch-request ledger contract;
  read-only actual-state status composition through the existing verify→sync providers, with the
  transcript-owned active role left explicit as unavailable to the separate status process;
  and the stage's acceptance yardstick — the
  seeding unit is the **independently violable rule**, split rather than waived, with no exemption
  class. **Accepted** in [ADR 0012 D06](0012-stage1-contracts-and-vocabulary.md#d06--stage-1-accepted-scope).
- [0013 — Hook survivability and crash posture](0013-hook-survivability-and-crash-posture.md) — the
  measurement-amendable half: top-level guard in all eight spawned entry points with **crash-open**
  posture including deny-class hooks (fail-closed gated on a live probe + test + tested recovery),
  **probe-gated** Codex timeout support where parse acceptance is not support, timeout budgets
  derived by hook class from measured worst cases, and a **bounded input envelope** whose oversize
  path degrades fail-open with exactly one safe diagnostic. Caps are compatibility boundaries, not
  tuning constants. **Accepted** in [ADR 0013 D02](0013-hook-survivability-and-crash-posture.md#d02--bounded-input-and-timeout-evidence-sequence);
  N6 owns the still-open timeout evidence and literals.
- [0014 — Code rules: principles, standard ruff configuration, and profiles](0014-code-rules-catalog-and-language-profiles.md)
  — universal principles, standard linter configuration, language/environment profiles and the
  `akmon check` wrapper over project-owned checks.
- [0015 — Mission and effective resource allocation](0015-mission-and-resource-allocation.md)
  — human attention, joint decision quality and model work optimized for total outcome, bounded
  by truthfulness and product-goal fit.
- [0016 — Thematic decision records and owner acceptance](0016-decision-records-and-owner-acceptance.md)
  — separates open design, accepted blocks, implementation state and evidence; supersedes the D2
  lifecycle and defines stable block IDs plus legacy lookup.
- [0017 — Skill discovery and delivery](0017-skill-discovery-and-delivery.md)
  — one result-first selector description and compatible Claude/Codex delivery.
- [0018 — Release alignment and update lifecycle](0018-release-alignment-and-update-lifecycle.md)
  — version consistency, hand-owned alignment boundaries, explicit update and rollback.
- [0019 — Collaboration guidance changes from the A22 evaluation](0019-collaboration-guidance-from-a22.md)
  — A22's accepted outcomes with the evidence in plain terms; D01: no new claim-calibration rule,
  since neither the clause nor the worked examples improved on the standard in context on two vendors.
- [0020 — Node.js consumers: a JavaScript implementation, an npm carrier, one behavioral spec](0020-node-consumers-js-implementation.md)
  — two permanent implementations (Python, JavaScript) bound by a normative process-level
  conformance corpus; Python-free only in Node `package` mode; JS + JSDoc, Node ≥22, vendored
  smol-toml; npm carrier with one version line and file list; `node` hook wiring; all tools ported
  behind `akmon tool` and exported for JS projects; Node checks per ADR 0014; a native port may
  diverge in the runtime layer, never in product behavior, each divergence registered. Narrows ADR 0009
  D01/D02 for executable code.
- [0021 — The athlos: bounded work, deferred handoff, and its adjudication](0021-athlos-deferred-work-packages-and-handoff.md)
  — an **athlos** (ἆθλον) is the bounded labor, held distinct from its frame (`zone`, already a
  delegation-ledger column) and from its doer (`k_*`); a work package written during work, not by
  waking a large session; one `deferred` backlog line and a composed resume prompt; the pressure
  notice names the package before `/compact` (amends 0006/D03's advice text only). D05 and four open
  requests (handle transfer, the frame word, the middle holder, the briefs' trigger) stay unaccepted.
- [0022 — The local layer, its index, and the plan](0022-local-layer-index-and-plans.md)
  — one ignored `<DEV>/local/` for everything a session resumes from (`meta/local/` in akmon), raw
  material in `.tmp/`; references run local → project only; a local index in the project row format
  whose local-only rows carry an id `_T<n>`, a plan is one file in `plans/`, a task one row or
  one `tasks/` file, a handoff kit in `handoff/` holds the rest; no per-task folder in the tracked
  tree; a plan is a goal-bearing working document
  with S.M.A.R.T. criteria, not a queue and not kept in history; pipelines own the facts, two skills
  (`plan`, `roadmap`) own the procedure, development skills in `<DEV>/skills/`; the dev root is
  resolved by code from a one-line `.aitna-root` file, never from the environment. Supersedes 0021/D01's path and 0021/D02's line home in part; amends 0002's scope.
- [0023 — Where project documents live](0023-project-documents-layout.md)
  — lasting knowledge in `docs/` (`docs/adr/` for decisions, `docs/design/` for living designs, flat);
  process and evidence (tasks, roadmap, reviews, measurements, experiments, benchmarks, local layer) in
  `<DEV>`; one code accessor resolves the paths, detects an existing project directory and takes an
  override in `.akmon.toml`; akmon moved its own `meta/decisions` and `meta/design` to `docs/adr` and
  `docs/design` in one commit; names for `specs/`, `guides/` and `reference/`, and what stays
  with a skill; a specification in `docs/specs/`, in OpenSpec's notation, with a delta file for a landed one
  and a checked trace from a test.
- [0024 — The second opinion is chosen by model priors, down one locally-prioritised ladder](0024-second-opinion-by-model-priors.md)
  — a provider is a **carrier × priors** pair and diversity is tested on a closed family vocabulary,
  never on the vendor; one `providers` table replaces the four owners of the answer; a prior is
  **declared, not snooped** — local overlay → project → akmon's own knowledge → ask, with no carrier
  settings file, dot-directory, environment value or live probe consulted and `PATH` presence the only
  host fact; an owner may **declare a carrier outright** (an argv list, a `{model}` placeholder, the
  prompt by argv or stdin, `family` required, `repo` honestly `unknown` unless stated), so a harness
  akmon never measured still gives a second opinion as config rather than as a release; one flat
  `carrier[:model]` ladder, team default replaced whole locally; a reviewer differs in harness, model
  **and** family, same family only as the disclosed last resort; `claude`/`codex`/`qwen` ship (qwen
  with its probe), the gateway shape ships with no row. Supersedes 0005 item 5; retains 0004/D02.
- [0025 — Actors and the action repertoire](0025-actors-and-action-repertoire.md)
  — who drives a run (developer, autonomous agent, non-developer) is an axis of its own, set at
  launch and fixed for the run; a permission is a closed repertoire of allowed actions plus a short
  list of unconditional prohibitions, result quality weighed above bypass risk, the bypass contained
  by isolation and forge limits; a run's instructions and skills are generated run-local and never
  committed; a project's own grants are trusted by an owner-accepted digest, as a measured trial;
  a hook's ask becomes a deny only when nobody attends the run.
- [0026 — Agents of the delivery chain](0026-agents-of-the-delivery-chain.md)
  — architect, engineer and review are roles of one development agent; learning, integration
  (decides a merge, sorts findings into blockers and new tasks), release (branch, commit, pull
  request, review without prompting) and publish (tag, publish) are agents of their own; agent definitions sit apart from the
  roles, and the learning agent is recalled after 10 sessions or 7 days and before a pull request;
  agents are listed in the order of the chain. Supersedes 0001 D5 in part.
- [0027 — Names of agents, actors, roles and delegates](0027-names-of-agents-actors-roles-and-delegates.md)
  — "agent" is the unit of responsibility; actor values `developer`, `autonomous`, `guided`; the
  declaration becomes `🧭 role:`; a charter per agent in `agents/<agent>/`; `k_*` are delegates and
  bare "subagent" is the host's mechanism; "actor" has one meaning.
- [0028 — Park and resume: the kit, the dotted layer and the active kit](0028-park-and-resume-the-kit-and-the-dotted-layer.md)
  — the local layer becomes `<DEV>/.local/` and the home of work `<DEV>/.ergon/`; one folder (a kit)
  per piece of work holds plan, steps, park note, resume prompt, briefs in rounds and material; the
  act is *park*, the state `parked`, the branch `_aitna/<id>-<name>` with the kit's own string; plan →
  task → step; a session's active kit and the confirmed switch of task; scratch in three tiers.
  Supersedes parts of 0022 D01/D03/D04 and 0021 D01; amends 0021 D03 and 0008 §4.
- [0029 — Ergon, athlos, step: one method of work](0029-ergon-athlos-step-one-method-of-work.md)
  — three fixed levels, ergon → athlos → step, each with a result of its own, promotion not nesting;
  *ergon* names the piece of work (kit retires), *athlos* the unit (job retires), no *argos*; the key is
  id + `zone:`; only a session holds a lease, the head holds the ergon and one athlos at a time; the
  record in the folder, the harness the transport; worktrees follow the harness; only an explicit export
  moves an ergon; work stays inside the project and a tree has one writer; a
  task has a work branch and agents gather beside it. Supersedes parts of 0028 D02/D08/D10 and 0021 D04; amends 0028 D11.
- [0030 — Models are measured by one method and ranked per role, apart from the harness](0030-models-are-measured-by-one-method-and-ranked-per-role.md)
  — a graded probe suite (hidden tests, gold-sanity gate, no model-written oracle), a score keyed by
  model, case set, envelope and scaffold, three bands against a hand-measured reference with a 5-point
  margin; a harness is a provider row and a binding is evaluated, measured locally or declared; the
  runner is `tools/model_profile/` with a JavaScript twin over shared configuration, state in the local
  layer, first shipped set `claude` and `codex`. Extends 0004 and 0024/D02.
- [0031 — Work styles: delegating and controlling, apart from the actor and its access matrix](0031-work-styles-delegating-and-controlling.md)
  — a style is a developer run's split of the work and never widens a permission; two fixed bundles
  (delegating by default; controlling: stages in sessions the developer starts, the main checkout, one
  printed block commit, carried prompts in the developer's language, mechanical delegation kept); set by
  `/style`, `.local/work.json`, `[work] style`, switched by the owner at a park boundary; access is a
  matrix of actor × action × place carried by the launcher's environment value, the autonomous actor
  commits and pushes its own branch. Extends 0025 and 0029.
- [0032 — akmon-browser: one shipped skill for an agent working in a real browser](0032-akmon-browser-a-shared-browser-skill.md)
  — one development skill over one Node tool and the pinned `chrome-devtools-mcp` server, for six scenarios
  (shared window, e2e attach, extension bench, web check, tracker and wiki reading, joint debugging);
  set up only on request; one Chrome per project, a foreign one only through `attach`; the skill reads
  through the interface with no direct requests; the developer's session's tool, not an autonomous run's;
  recording scope is the user's, a secret redacted at capture. Extends 0022/D07 and 0031/D07.
- [0033 — The starting context by audience: the head, the delegate, the autonomous run](0033-starting-context-by-audience.md)
  — accepted D01–D06 (task A49): a floor for every agent, the owner-dialogue rules for the session the
  owner attends, `rules/unattended.md` for delegates and autonomous runs, each delivered by hooks per
  harness, one version where a harness cannot separate; amends 0018/D02 and 0012.
- [0034 — Work orchestration: routing work to carriers, models and sessions, and learning from the return](0034-work-orchestration.md)
  — accepted D01–D18 (task A83): a dispatch and a decision point; the material on four levels, raw
  material local; a portable bundle; the pilot tool with its twin and its return half fixed; outcome
  labels; one launch layer for every carrier start; several deciders ordered by cost; a review cycle
  by a policy per point; live-session messaging as a measured carrier, a hand-over as a checkpoint and
  a report; the decision module, now `veta` (ADR 0034/D20); one checkpoint per session; the plan view; the
  development-efficiency concept; the specification's cycle as a pipeline, a tool and a skill, scaled by
  risk; `peira`, hypotheses tried before a design. Amends 0030/D04; extends 0024, 0030, 0031.
- [0035 — lemnos: the general repository, and where a new project starts](0035-lemnos-the-general-repository.md)
  — accepted D01–D05 (task A51): an archetype, not a mount mode; one member table by remote with five
  relation words; a command judged by its target's repository; task branches with no exception; a new
  project tried in the lemnos's peira and copied out. Extends 0009 and 0034/D18.
- [0036 — The task model: one id, one label vocabulary, the tracker as the record](0036-the-task-model.md)
  — accepted D01–D07 (task A94): a task id `<resource>:<key>`; trackers declared in `.akmon.toml`; `veta`'s
  outcome-label vocabulary for every row; the issue canonical where a tracker is declared; the first result a GitHub
  task read, checked and closed into an outcome; adapters registered by kind, GitHub over REST the only one shipped.
  Amends 0034/D08.
- [0037 — A skill states its goal, invariants and gotchas; the skills a package ships](0037-skills-goal-invariants-gotchas-and-the-skills-a-package-ships.md)
  — accepted D01–D06 (task A56): a skill's body is the goal, the choices, the invariants and the gotchas; a package's
  skills follow the package-skills design; `akmon sync` applies the prefix; a share of the measured listing limit; the
  check before publish a verb of A56's check that `release` calls; a decision record names the artifact applying it.
  Extends 0017.
- [0038 — Questions to the owner: decide and list what is settled, ask only what is the owner's](0038-questions-to-the-owner.md)
  — D01–D13 (task A97): one decision and one skill own how a point is routed and asked; a
  framing check; gate 0 settled → decided and listed; gate 1 authority → asked; gate 2 taste, then risk; external
  sources for a model, math, pattern or architecture point; a decision ledger in place of cards; what reaches the owner
  opens with its context; delegates filtered through the head; a blind check for high stakes; the routing a veta point,
  `question.route`; packages, with architecture and security one by one; a shadow cycle before binding. Once they bind, amends the collaboration rules, the common guardrail, the unattended rules and knowledge-lookup.
