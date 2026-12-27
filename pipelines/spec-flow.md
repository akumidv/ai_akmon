# Pipeline: spec-flow

The cycle a change takes from a question to a merged, documented contract: explore, specify, review,
implement, verify, land, merge. It owns the **stages** and the **scale** — which stages a change takes. The
other pipelines name the stage they serve and link here; none restates it.

> A pipeline is a **declarative, ordered cycle** — the steps and their gates, not a script. The notation
> a specification is written in is read by `akmon tool spec check`; this file says only when each stage is
> used.

## When

A change whose behaviour a test can state. Read the [scale](#scale--which-stages-a-change-takes) first: a small
change skips the specification, a large one takes every stage.

## Stage 0: explore

- **Carrier:** a hypothesis with its bar written before the first measurement, in the project's hypothesis
  record (peira), or a survey under [design-flow](design-flow.md).
- **Role:** architect
- **Exit:** a verdict, kept even when it is "no"; a kept hypothesis becomes a requirement.

## Stage 1: specify

- **Carrier:** [design-flow](design-flow.md): a design and its specification `<subject>.spec.md`, every
  requirement with its scenarios and each scenario with its test; the acceptance condition at the coarsest scale.
- **Role:** architect
- **Exit:** the specification at `Stage: proposed`.

## Stage 2: review

- **Carrier:** [review-flow](review-flow.md) over the specification: `akmon tool spec check`, a second opinion
  from another model family, the audit pass; the owner accepts the ADR blocks.
- **Role:** review, owner
- **Exit:** the specification at `Stage: accepted`.

## Stage 3: implement

- **Carrier:** [code-flow](code-flow.md) in a job worktree: one athlos per tag, its steps the scenario ids,
  the brief's accept-when that list; `akmon tool spec show <athlos>` prints where each step stands. A choice
  outside the specification stops the stage.
- **Role:** engineer
- **Fresh start:** the accepted specification is committed first, as a checkpoint, and the implementation
  starts in a fresh session from the brief — never in the session that discussed the specification, whose
  rejected options would leak into the code.
- **Exit:** commits in the job worktree with the named tests passing.

## Stage 4: verify

- **Carrier:** [review-flow](review-flow.md) against the specification: the named tests pass — `akmon tool spec
  verify <athlos>` runs them through the project's runner and reports each step — `akmon tool spec check` is
  clean, a `live` scenario has its measurement row.
- **Role:** review
- **Exit:** the report, each scenario id with its status and its test's output.

## Stage 5: land

- **Carrier:** `akmon tool spec land <athlos>` — the markers of the requirements tagged with that athlos
  resolve, its delta file is merged and deleted, and the design sections and documents that must follow are
  printed — then the commit it prints, made by hand. It is a commit of its own and the last on the job branch that
  touches the specification, its delta or a test a scenario names; a later change to them is fixed forward, as a
  marker under the athlos's tag and a new landing, never by rewriting history.
- **Role:** architect
- **Exit:** the athlos's requirements landed; the specification `Stage: landed` when no marker is left.

## Stage 6: merge

- **Carrier:** the owner's squash of the job branch (the carry in [code-flow](code-flow.md)), or an autonomous
  run's pull request — only after stage 5; the review reads the change against the target.
- **Role:** owner
- **Exit:** the target branch holds only what was built and checked.

## Scale — which stages a change takes

Not every change takes every stage. The first row whose signal holds decides, read from the top.

| Scale | Signal (any one) | Stages | What is written |
|---|---|---|---|
| **uncertain** | the design rests on an assumption not yet checked whose failure would change it — a performance bar, a library's behaviour, a model's ability, a user's need | 0 first, then by size | a hypothesis; then as below |
| **large** | several athloses or blocks; a new public contract — a tool, a file format, a schema, a CLI verb; a rule that binds other work; more than one owner decision | 1–6, with the accepted specification reaching the target branch before the implementation athloses, which each branch from it | an ergon, a design, a specification, ADR blocks |
| **medium** | new behaviour inside one block, one athlos; at most one owner decision, put as a decision request | 1 (short), 3–6, the requirements on the athlos's own job branch | requirements added, modified or removed against the block's existing specification — in the file until it lands, in a delta file once it has; an athlos in the block's ergon |
| **small** | a fix or a change inside existing behaviour; no new contract; no owner decision | 3, 4, 6 | a task row and the test that fails before the change; no specification |

The signals are the athloses, a public contract, a rule for other work, the owner's decisions and an unchecked
assumption — never the size of the diff. A change that grows past its scale while it is built stops and is
re-scaled, the same as a choice outside the specification.

## Gates (must hold to advance)

- **Before stage 3:** the specification is `accepted` and committed, and each athlos it tags is ready — `park
  hold` refuses the lease of one that is not.
- **Before stage 5:** the named tests pass and the athlos's review and its fixes are done.
- **Before stage 6:** the athlos is landed.

## Done

The change is merged with its requirements landed, its tests passing, and the design and the user's
documentation following the landed text.
