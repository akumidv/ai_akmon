# 0035 — lemnos: the general repository, and where a new project starts

- **Status:** Accepted for **D01–D05**. The owner answered each code in session under task A51:
  D-HUB-SHAPE (A) one concept with two uses, D-HUB-NAME `lemnos`, D-LEMNOS-RELATIONS (a), D-LEMNOS-BRANCH
  (b); and, under A83, D-HYP-NAME (a), which names the folder a new project starts in (D05).
- **Owner:** akuminov@gmail.com
- **Places:** [0008](0008-mythological-naming-aitna-akmon-kyklopes.md), amendment "the reservoir gains lemnos",
  which reserved the name and left its behaviour to this record.
- **Extends:** [0009](0009-packaging-package-carrier-and-mount-modes.md) (the mount modes stay as they are) ·
  [0034/D18](0034-work-orchestration.md) (peira, where a new project's design is tried).
- **Design:** [lemnos](../design/lemnos.md) and its [specification](../design/lemnos.spec.md).

## Context

A developer works on many projects. akmon attaches to each one, but there was no place from which one person
works on all of them: where their knowledge of each project lives, where their own skills and tools live, where a
change that crosses projects is judged by the repository it touches, and where a new project is designed and tried
before its repository exists. Another project had solved the same problem with a *workspace root*; this record
adapts it.

## Accepted decision blocks

### D01 — A lemnos is an archetype, not a mount mode

`Decision-ID: ADR-0035/D01`

A **lemnos** is a personal, private repository with no product code, never a member of another repository's
table. It is one value of the archetype field, `akmon init --archetype lemnos`, with its own card; the mount modes
of 0009 stay as they are. The archetype skips language detection, the test-runner pin and the product checks, and
`init` prints — never runs — the commands that create the remote and register a member. Its members are sibling
checkouts, never folders inside it; each keeps its own `_aitna/`, its own rules and its own branches.

### D02 — One member table, keyed by remote, with one word per relation

`Decision-ID: ADR-0035/D02`

The lemnos's committed record lists its members by **normalized remote URL**; checkout paths live only in the
gitignored local record, which never overrides a committed relation. Each member carries one **relation**, a word
that names a behaviour: `develop` (work on the whole member, under its rules, on its task branch — valid only in a
lemnos), `deliver` (touch only the surface through which something is delivered into it), `follow` (apply a
convention it has decided), `foreign` (every edit is a question to the owner) and `open` (editable from anywhere).
The table reaches an agent as one pointer line and a lookup, never injected whole.

### D03 — A command is judged by the repository its target belongs to

`Decision-ID: ADR-0035/D03`

An edit in a member from a lemnos session runs under the member's guards and rules, not the lemnos's; the judgement
sits on the command parser of C1. A member with no akmon is `foreign`. Instruction files of an ancestor folder stay
out of a member's session, so a member checked out beside the lemnos never reads the lemnos's entry file as its own.

### D04 — The lemnos keeps task branches, like every project

`Decision-ID: ADR-0035/D04`

The lemnos works on task branches and never commits to its default branch unless the owner asks — the guardrail's
rule with no exception. The other project's root committed straight to its default branch with the task key in the
subject; that is left out: one rule everywhere costs a few branches in a personal repository and spares every guard
and every reader an exception.

### D05 — A new project starts in the lemnos's peira and leaves as a copy

`Decision-ID: ADR-0035/D05`

A project with no repository yet is a `design` hypothesis in the lemnos's `peira/` (0034/D18), its future remote
named as its target. When the owner has created the repository and attached akmon to it, graduation copies the
design and its measurements into the new project — never overwriting, never committing — and the lemnos adds it to
its table as `develop`. An existing project to which akmon is attached takes none of these steps: its hypotheses,
designs and specifications live in it, and the lemnos only lists it and keeps the developer's page on it.

## Rejected alternatives

- **lemnos as a second axis beside the archetype:** it changes what `init` does and nothing else an axis would
  carry; one card is enough (D-HUB-NAME).
- **Members as folders inside the lemnos:** a member would read the lemnos's rules as its own and lose its own
  branches.
- **The lemnos on its default branch** (D-LEMNOS-BRANCH (a)): a bounded exception to the guardrail, refused for one
  rule everywhere.

## Reconsider when

- The command parser of C1 cannot attribute a target to one repository for a class of commands.
- A team, not one person, shares a lemnos.

## Consequences

- akmon gains an archetype card, a relation check and a guard that reads the target's repository; nothing changes
  for a project that is not a lemnos.
- A new project's first design and measurements come with it into its repository; the lemnos keeps only its member
  line and page.
