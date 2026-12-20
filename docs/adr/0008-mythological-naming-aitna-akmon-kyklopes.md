# 0008 — Mythological naming: `_aitna` (forge-workspace), `akmon` (the standard), Kyklōpes (`k-`)

- **Status:** Accepted (naming locked; on-disk migration is [V1](../../meta/TASKS.md), owner-timed). Supersedes
  V1's earlier English `anvil` choice.
- **Owner:** akuminov@gmail.com
- **References:** backlog [V1](../../meta/TASKS.md) (execution scope, both keystone and the alphavar consumer) ·
  README [naming section](../../README.md) (the operative explanation a consuming project reads) ·
  V1's predecessor framing (`ai_keystone`→`ai_anvil`) which this replaces.

## Context

The names were a **mixed metaphor**. `keystone` is masonry (an arch's central stone); `_forge` is a
smithy; the `k-` subagent prefix (`k-explorer`, `k-implementer`, …) was merely "keystone-derived". Three
unrelated images for one system. V1 already recognised this and proposed collapsing to a single smithing
metaphor by renaming `keystone` → `anvil`, but plain English `anvil`/`forge` left the `k-` prefix
unexplained and carried no other hook.

The owner chose to seat the whole system in **one myth cluster**: Hephaestus's forge beneath **Mount
Etna**, where the **Cyclopes** work the **anvil** to hammer out the thunderbolts of Zeus. It is coherent
(one scene, not three metaphors), it retro-fits the `k-` prefix for free, it opens a reservoir of names
for future entities, and the workspace name gains an **ai** hook.

## Decision

Adopt a three-name mapping drawn from the cluster. The vocabulary *is* the purpose statement: the shared
standard is the **anvil** every project is hammered into shape on, worked by the assistant's smiths,
inside each project's own forge-workspace.

| myth (Greek) | role in the system | current name | new name |
|--------------|--------------------|--------------|----------|
| **Aitna** (Αἴτνη) — the volcano the forge sits under | each project's **dev-layer workspace** (the fire where the project is built); begins with **ai** | `_forge/` | `_aitna/` |
| **akmon** (ἄκμων) — the anvil in the forge | the **shared standard** mounted inside the workspace | `keystone` (repo `ai_keystone`) | `akmon` (repo `ai_akmon`), mounted at `_aitna/akmon/` |
| **Kyklōpes** (Κύκλωπες) — Zeus's smiths (Brontes, Steropes, Arges) | the **subagents** — the `k-` prefix | `k-*` | `k-*` (prefix kept, re-read as *Kyklōpes*) |

Load-bearing points:

1. **Containment is literal.** The anvil sits *inside* the volcano-forge, exactly as `akmon/` sits inside
   `_aitna/` — the same nesting as today's `_forge/keystone/`. This is what fixes the assignment:
   keystone (the contained standard) = anvil; `_forge` (the container workspace) = the volcano-forge.
   The reverse mapping would put a volcano inside an anvil.
2. **The `k-` prefix does not migrate.** It stops meaning "keystone" and starts meaning "Kyklōpes" — a
   pure re-reading, zero code/doc churn on the prefix. Orthogonal to [V2](../../meta/TASKS_ARCHIVE.md)'s `k-synthesizer`
   → `k-auditor` rename, which changes the *suffix* only.
3. **The `ai` hook lands on the visible touchpoint.** `_aitna/` is the folder every consuming repo shows;
   it advertises "this repo is worked by the AI apparatus" at the point of contact, while the engine
   inside carries the terse product name `akmon`.
4. **Reservoir for future entities** (name once, from the same scene): **keraunos** (κεραυνός,
   thunderbolt) — a shipped deliverable/release; **Hephaistos** — the orchestrator; **Brontes / Steropes
   / Arges** — smith tiers; **sphyra** (hammer) / **physa** (bellows) — tools.

Execution (repo rename, folder/mount move, `.keystone.toml` → `.akmon.toml`, `_forge`→`_aitna` in the
alphavar consumer incl. the `_forge.*` import path, doc sweep with older ADRs grandfathered) is one
migration release, scoped in [V1](../../meta/TASKS.md). Cheapest now — alphavar is the sole consumer.

## Consequences

- One coherent metaphor replaces three; the previously-unexplained `k-` prefix becomes the best-motivated
  name in the set, at no migration cost.
- Discoverability caveat: `aitna` reads as "Etna" only to those who know the myth — hence the etymology
  lives in the README naming section, not just here. Two Greek A-words (`aitna` / `akmon`) sit adjacent;
  they are conceptually nested (folder ⊃ engine), which is the mnemonic, but a beginner may briefly
  confuse them.
- Older ADRs and design docs keep the `keystone`/`_forge` names (grandfathered per V1); this ADR + the
  README naming section are the canonical vocabulary going forward.
- The reservoir means future entities are named by lookup, not invention — reducing future naming forks.

## Amendment — the reservoir gains lemnos (A51)

**lemnos** (Λῆμνος) joins the reservoir of §4. It names a **general repository**: the one place from
which a developer works on their whole ecosystem. It holds its own `_aitna/` apparatus beside the
projects registered in it, and no product code. The island is where the smith god's forge stood, so it
belongs to the scene of this ADR — a volcano (`aitna`) and an island (`lemnos`) are two places of one
smith, and the nesting reads the same way: an ordinary project is one workshop with its apparatus
inside it, a `lemnos` repository is the island that holds many.

An ordinary project takes no name for being a workshop; only the general repository does. Whether
`lemnos` is a value of the archetype field or a separate axis, and what it changes in behaviour, is
decided in the ADR block that A51 produces, not here. This amendment only reserves and places the
name. That record is [ADR 0035](0035-lemnos-the-general-repository.md): an archetype value, not an axis.

## Amendment — the reservoir gains ergon (A59)

**ergon** (ἔργον) joins the reservoir of §4. It names **the work and what it has made so far**: the
folder `<DEV>/.ergon/` holds one kit per piece of work, live or parked, the way the forge of this ADR
holds work on the anvil. It is a place for work, not a state: the act of setting work aside is *park*
([ADR 0028](0028-park-and-resume-the-kit-and-the-dotted-layer.md)). In prose, `\.ergon\b` is the form to
search for — the substring sits in "ergonomics".

## Amendment — the reservoir gains metis (A88)

**metis** (Μῆτις) joins the reservoir of §4. It names **the decision module**: the separable module that
answers a host's questions — which route, is this finding real, does this hypothesis hold — and learns from
what was later proven ([ADR 0034/D13](0034-work-orchestration.md)). Mētis is practical counsel, what to do in
this case. Zeus swallowed her so that her counsel would speak from inside him, as the module lives inside its
host and answers it; their daughter Athena came out of his head when Hephaestus split it with his axe, which
seats the name in the forge of this ADR. In prose the module is still "the decision module"; `metis` is its
name — folder, package, command and schema prefix (`metis.ask`).

Withdrawn by ADR 0034/D20: the decision module is veta, named outside the reservoir; metis returns to the reservoir.

Its material has two levels, named by the folders that hold them:

- **doxa** (δόξα), opinion not yet proven — the journal, the outcomes, the caches, the proposals;
- **episteme** (ἐπιστήμη), proven knowledge — the parameters the review cycle accepted after its holdout gate.

The review cycle is the passage from doxa to episteme. Where each level lives for a host is the module's
design and, for akmon, [ADR 0034/D04](0034-work-orchestration.md).

## Amendment — the reservoir gains peira (A92)

**peira** (πεῖρα) joins the reservoir of §4. It names **the stage where a hypothesis is tried** before a design
rests on it, and the folder that holds those trials, `<DEV>/peira/` ([ADR 0034/D18](0034-work-orchestration.md)).
Peira is a trial, an attempt — the root of "empirical" and of "experiment"'s Greek kin. It completes the passage from
opinion to proven knowledge: *peira*, its trial against a bar fixed in advance, between an opinion and what
survived; the decision module's own levels are veta's (ADR 0034/D20). In prose the unit is still "a hypothesis"; `peira` is the stage, the folder and the tool
(`akmon tool peira`).
