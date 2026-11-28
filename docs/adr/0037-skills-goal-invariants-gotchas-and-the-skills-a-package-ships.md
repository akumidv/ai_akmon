# 0037 — A skill states its goal, invariants and gotchas; the skills a package ships

- **Status:** Accepted for **D01–D06**. The owner answered each code in session under task A56:
  D-SKILL-BODY (a), D-PKG-SKILLS (a) without the section-size limit, D-PKG-PREFIX (a), D-PKG-BUDGET (a),
  D-PKG-CHECK-HOME (a), and D-CARRIED-BY (a) under the name D-CARRIED-NAME (a).
- **Owner:** akuminov@gmail.com
- **Extends:** [0017](0017-skill-discovery-and-delivery.md) (the selector description and its result-first order stay).
- **Relates:** [0009](0009-packaging-package-carrier-and-mount-modes.md) (the package carrier) ·
  [0020](0020-node-consumers-js-implementation.md) (the npm package).
- **Design:** [package-skills](../design/package-skills.md). The checklist every skill follows is task A56's points
  1–20 in [meta/TASKS.md](../../meta/TASKS.md).

## Context

A skill that dictates steps a capable model would take on its own spends the listing and the context of every session
that loads it, and still misses the trap that broke the last run. A skill shipped inside a package has a harder reader:
a consumer's agent that has no repository, no `docs/` and no ADRs, sees only the copy installed with the package, and
shares one skill listing with every other package installed. Nothing said which of a package's capabilities its skills
cover, how two packages' skills avoid a name clash, how much of the listing a package may take, or what is checked
before a package with skills is published. And a decision record that carried the artifact applying it had no shape,
so a skill linked back to an ADR its reader could not open.

## Accepted decision blocks

### D01 — A skill's body is the goal, the choices, the invariants and the gotchas

`Decision-ID: ADR-0037/D01`

The body of a skill holds the goal, the choices that change a correct result, the invariants — an authority gate, an
order that matters, what must never happen — and the gotchas. A step stays only where skipping or reordering it gave
a wrong result someone saw, or where it is itself an invariant. A gotcha is one entry, `- **<trap or symptom>** —
<what to do>`, taken only from a failure that happened, never a hypothetical one; a trap a check can catch becomes the
check, and the entry names it. A skill with no trap yet has no gotchas section. A model pass, run on request, looks for
a step a capable model takes unprompted and a procedure dictated where a goal would do. A trap found in another
package's skill becomes a task in that package's repository.

### D02 — A package's skills follow one design, for the wheel and the npm package

`Decision-ID: ADR-0037/D02`

A skill a package ships follows [package-skills](../design/package-skills.md): it holds only what a consumer needs,
changes in the commit that changes the code it describes, and is chosen from the package's public surface, split by
usage intent; every public capability family is placed in a skill or named as served by the code alone; a skill is
self-sufficient and cites only what ships with it; its claims are read from the code at the lowest admitted versions;
its examples run against the built package; the build maps `skills/` into the wheel and into the npm package by its own
configuration, beside the README and the CHANGELOG. No size limit is set on a section.

### D03 — `akmon sync` applies the package's prefix

`Decision-ID: ADR-0037/D03`

A package names its skills by topic (`data`, `pricing`). When `akmon sync` installs a package's skill in a consumer, it
names it `<prefix>-<name>`, the prefix derived from the distribution's name, so two packages' skills of the same topic
do not collide. A skill names a sibling in prose as the consumer sees it.

### D04 — A package's descriptions spend a share of the measured listing limit

`Decision-ID: ADR-0037/D04`

Every session lists every installed skill's description. A package's descriptions together stay within a share of the
listing limit that A55 measures, recomputed when that measurement is renewed; a skill is never split to save listing.

### D05 — The check before publish is a verb of A56's skill check, and `release` calls it

`Decision-ID: ADR-0037/D05`

Before a package with skills is published, one check compares the skills in the built package with the source both
ways, runs the examples against the built package, and checks the description budget, the links and the card. It is a
verb of A56's skill check: it runs on its own, and the `release` skill calls it. akmon's own release runs it on akmon's
wheel and npm package.

### D06 — A decision record names the artifact that applies it; the artifact does not link back

`Decision-ID: ADR-0037/D06`

An ADR block or a design that a shipped artifact applies carries `Applied in: <path> § <section>` — a skill, a rule, a
pipeline or a check — and the artifact states the fact for its own reader without a link to the record. A point taken
from outside material cites its source as a link in the design and the ADR block that record it; a point from the
owner or the project's own work cites nothing; a shipped artifact carries no source link. `verify` checks that an
`Applied in` target exists (C230).

Applied in: [pipelines/design-flow.md](../../pipelines/design-flow.md) § Artifacts.

## Rejected alternatives

- **A skill written as a procedure, step by step:** the model takes most steps unprompted; the listing and the context
  pay for every line, and the trap that broke a run is buried among them.
- **A size limit per section of a package skill** (part of D-PKG-SKILLS): a count of characters says nothing about
  whether a line saves a mistake; point 2 of A56 already deletes a line that does not.
- **The package writes its prefix into the skill's name:** every package would repeat the rule and get it wrong in its
  own way, and a skill used inside its own repository would carry a prefix it does not need there.
- **A fixed character budget per package:** the listing limit belongs to the harness and moves with its version; a
  number written once goes stale.
- **A separate pre-publish tool:** a second reader of the same skills would drift from A56's check.
- **A skill that links back to its ADR or design:** a consumer's agent cannot open either; the link breaks exactly where
  the skill is read.

## Reconsider when

- A harness reads a package's skills in a namespace of its own, so a prefix is no longer needed.
- A55's measurement shows the listing limit no longer binds.

## Consequences

- A56's skill check gains a verb for the check before publish, and `release` calls it.
- `akmon sync` gains the prefix when it installs a package's skill.
- `verify` gains the `Applied in` check (C230).
- D01–D05 gain their `Applied in` lines when A56 builds the skill check and the skills that apply them; the A56 row
  points here.
