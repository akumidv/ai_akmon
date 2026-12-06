# lemnos — the general repository, and where a new project starts

> Task **A51** · specification [lemnos.spec.md](../specs/lemnos.spec.md) (accepted) · decision blocks
> [ADR 0035](../adr/0035-lemnos-the-general-repository.md) · the name: [ADR 0008](../adr/0008-mythological-naming-aitna-akmon-kyklopes.md),
> amendment "the reservoir gains lemnos". The outline in A51 is the owner's; this design writes it out and adapts
> the other project's *workspace root*, which solved the same problem.

## 1. The problem

A developer works on many projects. akmon attaches to each one, but there is no place from which one person works
on all of them: where their knowledge of each project lives, where personal skills and utilities live, where a
change that crosses projects is judged by the repository it touches — and where a **new project** is designed
and tested before its repository exists ([peira](work-orchestration/peira.md) §5).

## 2. Current truth — the delta base

| Fact | Owner | Where |
|---|---|---|
| *lemnos* reserved: a general repository holding its own `_aitna/` beside the projects registered in it, no product code | ADR 0008 (amendment) | — |
| the outline: one concept, two uses; one member table keyed by normalized remote URL, checkout paths only in a gitignored local record; one relation vocabulary, *develop* valid only in a lemnos; one guard rule — a command is judged by the repository its target belongs to (on C1's parser); a pointer line and a lookup, never injection; *lemnos* is its own archetype card, not a second axis | the owner, A51 | `meta/TASKS.md` |
| archetypes: eight, a free-text record value written by `akmon init --archetype` | `ARCHETYPES.md`, `src/akmon/_init.py` | — |
| mount modes: submodule, vendored, subtree, package | ADR 0009 | — |
| `init` attaches to an existing directory; a new project is created by hand first | `BOOTSTRAP.md` B1, B2 | — |
| nothing of lemnos exists in code | — | — |

## 3. What a lemnos is

A **personal, private repository** with no product code, never a member of another repository's table, never
shared. It holds:

- `_aitna/` — akmon's apparatus, as in any project, plus the developer's own skills, tools and memory;
- the **member table** in its record — every project the developer works on, by remote URL, with its relation;
  checkout paths in the gitignored local record;
- a **page per member** — what the developer knows of it: how to run it, its resources and access notes (the
  pages are the consumer's own, A40);
- `_aitna/peira/` — the **new projects** and splits still without a repository (B8).

Its members are **sibling checkouts**, never folders inside it. Each keeps its own `_aitna/`, its own rules and its
own branches.

**Relations** (D-LEMNOS-RELATIONS (a)) — one word per member, each naming a behaviour:

| Relation | What a lemnos session may do in the member |
|---|---|
| `develop` | work on the whole member, under the member's rules, on its task branch — valid only in a lemnos |
| `deliver` | touch only the surface through which something is delivered into the member |
| `follow` | apply a convention the member has already decided |
| `foreign` | nothing without asking: every edit is a question to the owner |
| `open` | edit from anywhere |

## 4. What the archetype changes

`akmon init --archetype lemnos` — the mount modes stay as they are (ADR 0009); lemnos is an archetype, not a mode:

- **no product checks**, no language detection, no test-runner pin;
- the **relation *develop*** is allowed: a member is worked on from here, under its own rules, on its own task
  branch;
- the lemnos itself keeps **task branches**, like every project: the guardrail gains no exception
  (D-LEMNOS-BRANCH (b));
- **ancestor instruction files stay out** of its sessions and of its members' sessions — a member checked out
  beside the lemnos must not read the lemnos's `AGENTS.md` as its own;
- `init` prints, and never runs, the commands that create the remote and register the first member.

## 5. A new project, from the first idea to its repository

1. **Hypothesis** — `akmon tool peira new <id>-<slug> --kind design --target <future remote>` in the lemnos
   (B8): scope, open decisions, measurements, a prototype if a question needs code.
2. **The repository** — the owner creates it; `akmon init` attaches akmon there (any archetype).
3. **Graduation** — `graduate <id>-<slug> --to <checkout>`: the design and its measurements are copied into the
   new project's `docs/design/` and `<DEV>/experiments/`; the owner commits.
4. **Membership** — the lemnos adds the project to its member table as *develop*, with its page.

An **existing project** to which akmon is attached takes none of these steps: its hypotheses, designs and
specifications live in it (B8 §5); the lemnos only lists it and keeps the developer's page on it.

## 6. The guard across repositories

A command is judged by the repository its target belongs to, not by the one the session opened in: an edit in a
member from a lemnos session runs under the member's guards and rules. This sits on C1's command parser. A
member with no akmon is a *foreign* relation: any edit is a question to the owner.

## 7. What is taken from the other project's workspace root, and what is not

| Taken | Left out or open |
|---|---|
| a personal archetype with no product; `init` skipping language, runner and product checks; printing, not running, the remote and submodule commands | its notes stores tied to an indexer (out of A51's scope) |
| members by name in the committed record, paths in the local one; *develop* valid only here | its own name for the folder of designs — B8's `peira/` is used |
| a page per member; siblings, never nested | its stack runner (`stack`) — later, if wanted |
| the guard judging by the target's repository; ancestor instruction files kept out | **working on the default branch** with the task key in the commit subject — left out: the lemnos keeps task branches (D-LEMNOS-BRANCH (b)) |

## 8. Decisions taken

| Code | The owner's answer | Where |
|---|---|---|
| **D-HUB-SHAPE** | (A) one concept, two uses | A51 |
| **D-HUB-NAME** | `lemnos`, its own archetype card, for the general repository only | ADR 0008, A51 |
| **D-LEMNOS-BRANCH** | (b) task branches, like every project; no exception to the guardrail | ADR 0035, §4 |
| **D-LEMNOS-RELATIONS** | (a) `develop`, `deliver`, `follow`, `foreign`, `open` | ADR 0035, §3 |

## 9. Open

None.

## 10. Resume point

**Written:** this design; the [specification](../specs/lemnos.spec.md) (accepted); [ADR 0035](../adr/0035-lemnos-the-general-repository.md).
**Built:** nothing. Depends on C1's parser for §6 and on B8 for §5.
