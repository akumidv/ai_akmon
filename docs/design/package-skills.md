# The skills a package ships

> **Stage: accepted.** Task: A56, its half on the skills a package ships (D-PKG-SKILLS (a)). The checklist every skill
> follows — a package's and akmon's own — is A56's points 1–20 in [meta/TASKS.md](../../meta/TASKS.md); this design adds
> only what is particular to a skill that reaches a consumer inside a package. Its decisions are in §12 and
> [ADR 0037](../adr/0037-skills-goal-invariants-gotchas-and-the-skills-a-package-ships.md) D02–D05.

## 1. The problem

A package — a Python wheel or an npm package — can carry skills for the agents of the projects that install it. Its
reader is a consumer's agent: it cannot ask the author, it has no repository, no `docs/` and no ADRs, and it sees the
skill only as the copy installed with the package. A skill written as for akmon's own sessions breaks there: its links
lead nowhere, its facts drift from the code it describes, and nothing says which of the package's capabilities it
covers.

## 2. What a package skill holds

- **Only what a consumer needs** to work with the package. Everything in it is public: every consumer installs the same
  package. The package's internal know-how stays in its development layer (`<DEV>/`).
- **The package repository is the source.** A skill changes in the commit that changes the code it describes; no copy,
  submodule or second repository.
- **A dependency's entities** (its columns, enums, types) are named and attributed to it, never documented again.

## 3. Which skills — from the public surface

Start from the public surface of the code the package ships: the names it exports (`__all__`, the package's `exports`),
the names its README presents, and the types a public entry point takes or returns, each named with the module it is
imported from. List the **capability families** on it: an outcome, its entry point, inputs, result and constraints.

- **Split by usage intent**, not by size or module: reading data, writing it and testing against the package are
  different skills, unless one consumer group does both through the same declarations. When the groups are unknown,
  decide them and state the assumption in the skill.
- What one consumer group uses together stays in one skill; a family others use alone has its own. No skill per module
  or per export.
- A name a consumer needs but nothing presents is a task for the package.

## 4. Coverage — every family placed

Each public family is either in a skill or **served by the code alone**, named so on the card of the nearest skill with
the reason. A family left out on purpose is named with its reason, so a gap is visible rather than unknown. An export
nothing in the package calls, takes or returns is named as unused — a task for the package. A workflow spanning skills
lives in the skill of its outcome and routes to its siblings; there is no workflow skill.

## 5. Is a skill worth writing

Keep a skill, a section or a reference only if it saves a recurring mistake or a reading of the source that can be
named, with the code and its docstrings as they are. What survives is the choices (a data family, scalar or batch, a
mode), the traps, and how to read a result. Install steps and environment setup are not skills; a step the package
needs in order to work (a plugin flag, an extra, a marker file it checks) is a trap.

A skill is **self-sufficient**: the package carries no `docs/`, so where the README or the docs explain a usage, the
skill holds its card, variations and traps, and routes only to what is installed and readable — a docstring, `help()`,
a reference, a sibling skill.

## 6. Names and metadata

- **Frontmatter** is the [Agent Skills specification](https://agentskills.io/specification): `name`, `description`,
  optional `license`, `compatibility`, `allowed-tools`; any other key under `metadata`. No key that one harness alone
  reads, and no `version`: the package owns it.
- **`metadata.owner`** is the owning repository, never a person's address.
- **The consumer's name** is `<prefix>-<name>`: the skill is named for its topic inside the package (`data`, `pricing`),
  and the prefix comes from the distribution's name — `akmon sync` applies it when it installs the skill in a consumer —
  so two packages' `data` skills do not collide. A skill names a
  sibling in prose as the consumer sees it.

## 7. The description budget

Every session lists every installed skill's description, so a package spends a share of its consumers' listing. Its
descriptions together stay within a per-package budget, a share of the listing limit A55 measures, recomputed when
that measurement is renewed, and spent where a skill's routes need it. More skills cost more listing: a skill is never
split to save it.

## 8. The card and the truth

- **The card does not copy what the installed code tells** — a signature, an enum's members, a table of defaults: it
  names how to read them. What the code does not tell, such as the domain of a null, the skill writes once.
- **Every claim is read from the code**, never inferred from a name or taken from the docs alone. Where docs and code
  disagree, the skill states what the code does and the disagreement is a task for the package.
- **A dependency's value is read at the lowest version the manifest admits**; a claim true only above it is a task for
  the package.
- **Behaviour in transition is described as it is now**, with the warning it emits — never by a date or "until vN": the
  CHANGELOG owns history. A defect found while verifying is written `Known defect in <version>`, the version at the
  commit read, and is a task for the package.

## 9. What a skill cites, and the way back

A skill cites only what ships: a path inside its own directory or a public URL — never `docs/`, an ADR or a task id.
The record of a decision points the other way: an ADR block or a design names the skill section that applies it,
`Applied in: skills/<name>/SKILL.md § <section>` ([design-flow](../../pipelines/design-flow.md) § Artifacts; checked by
C230), and the skill never links back. Code is not bound: whoever reads it has the repository.

## 10. Examples

An example runs as written from an empty directory against the **built** package at its lowest admitted versions —
never an editable install, which imports the source tree — and shows the output it printed after it. Its data is built
in a temporary directory from public names; an example that needs credentials, a network or data it cannot build says
`Not run: <reason>`. A measured claim or an error is shown by an example that prints it, never as prose.

## 11. Shipping

- **README and CHANGELOG ship beside the skills.** The README speaks to a consumer: it opens with the description's
  sentence, then a `Scope` of the limits, install (name, extras, the language floor, platforms), the public names, a
  quickstart that runs, and the skills as a consumer sees them. Development, tests, release and rationale stay in the
  repository. A relative link reaches only what ships beside it.
- **The build maps `skills/` into the package** by the build's own configuration, never by a copy step or a committed
  symlink: a wheel's `<pkg>/skills/` through the backend's package-data or include setting; an npm package's `skills/`
  through `files` in `package.json`. The README and CHANGELOG go beside it the same way.
- **The check before publish** is a verb of A56's skill check, which the `release` skill calls and which runs on its
  own before a release. It compares the skills in the built package with the source, both ways, runs the examples
  against it, and checks the description budget, the links and the card. akmon's own release runs it on akmon's wheel
  and npm package.

**Gotchas known from use:** a `description` holding ` #` or `: ` must be quoted, or a harness cuts it and the
specification's validator rejects it; a build directory left from an earlier build ships a file already removed from
`skills/`, so it is deleted before the build.

## 12. Decided

| Code | The owner's answer | Where |
|---|---|---|
| **D-PKG-SKILLS** | (a) every rule above but a section-size limit, for the wheel and npm | this design |
| **D-PKG-PREFIX** | (a) `akmon sync` applies the prefix, derived from the distribution's name, when it installs the skill in a consumer; the package names its skills by topic | §6 |
| **D-PKG-BUDGET** | (a) a share of the listing limit A55 measures, recomputed when the measurement is renewed | §7 |
| **D-PKG-CHECK-HOME** | (a) a verb of A56's skill check; the `release` skill calls it, and it runs on its own before a release | §11 |

## 13. Resume point

Every question answered (§12) and recorded in ADR 0037. Next: the check's specification, built with A56.
