# Pipeline: review-flow

The cycle the [review](../roles/review.md) role follows to turn a subject + a yardstick into a
findings report that `architect` (or, for a local fix, `engineer`) can act on.

> A pipeline is a **declarative, ordered cycle** — the steps and their gates, not a script.
> review-flow is **analysis only**: it never constructs the fix (that is
> [design-flow](design-flow.md)).

## When

Any time the question is *what is* and *how well does it meet its goal* — a state/quality
assessment of the product, a component, a functional part, or an element; a conformance check
against requirements/vision/environment; a hunt for problems, bottlenecks, or mismatches.
A request to *decide how it should be* goes to design-flow; a request to *build a decided
thing* goes to code-flow.

Over a specification, review-flow is the [review stage](spec-flow.md#stage-2-review) of the
[spec-flow](spec-flow.md) cycle; over a built athlos it is the [verify stage](spec-flow.md#stage-4-verify),
where the yardstick is the athlos's scenarios.
Before an athlos's branch is carried or a pull request is opened, `akmon tool spec pack <athlos>` is the entry
of that review: it reads what the branch changed against the target (see [tools/README.md](../tools/README.md)).

## Steps

1. **Frame** — fix the **subject** (product / component / element) and the **level**, and name
   the **yardstick** the subject is judged against (goal, vision, requirement, environment,
   user expectation). Link the applicable accepted decision blocks and distinguish checking
   conformance from challenging their premises. An unstated yardstick produces unfalsifiable findings.
2. **Decompose** — break the subject into parts and relations. Sweep deliberately: top-down
   (does the structure serve the goal?), bottom-up (do the parts add up?), and horizontal (do
   components and their interfaces fit?). Read the code/docs/runtime — verify against source,
   not memory. *Tier:* the evidence fan-out delegates to `worker` (`explore-search`).
3. **Measure** — compare each part against the yardstick. Record divergences as findings, each
   with **evidence** (file/line/behaviour/violated requirement) and the yardstick it fails.
   *Tier:* condensing bulk evidence delegates to `worker` (`summarize`).
4. **Calibrate** — rank findings by severity (load-bearing defect vs cosmetic nit) and note
   blast radius (local / crosses one boundary / crosses several). *Tier:* adversarial
   verification of the ranked findings goes to `reasoner` (+ `second-opinion` when enabled).
   - *Gate — audit (post-fan-out):* when a trigger fires — a **count floor**
     (`review_min_findings`, registry data) or the **structural trigger** (the Decompose
     fan-out split into ≥2 independently-checked zones) — route an `audit` pass
     (`k_auditor`, clean context) over the **gate-pack** (findings + the Frame yardstick +
     the coverage map). It looks for contradictions between independently-correct findings,
     **uncovered seams** between zones, re-ranking deltas, and a level verdict. Advisory; the
     orchestrator may skip above the floor — but **not silently**: on Claude the `gate-audit`
     hook counts the turn's findings and holds the hand-off once at or above the floor, so the
     skip is stated (C25). One bounded **loop-back** re-round on a material gap, then the owner
     decides.
5. **Hand off** *(gate)* — for each finding, state the **criteria a fix must satisfy**, and
   route it: a local fix → `engineer`; a structure/contract decision → `architect`; a wrong
   yardstick or a problem spanning several boundaries → escalate. **Stop at construction** —
   proposing the new structure is synthesis, not review.
6. **Report** *(gate)* — deliver the findings in chat first. Write it into a review doc or the
   backlog only after the owner agrees (Analysis before mutation). Separate implementation
   defects, changed premises and missing evidence; none is resolved merely by an ADR's
   acceptance. Reuse unchanged rationale without waiving requested full review or checks.

## Gates (must hold to advance)

- **At Calibrate:** when a trigger fires (count floor or ≥2 zones), the audit
  ran on the gate-pack, or the orchestrator's skip above the floor is logged; a material gap
  gets one bounded loop-back re-round before Hand off.
- **At Hand off:** every finding carries evidence + criteria and is routed; nothing is
  "fixed in place" inside the review.
- **At Report:** findings reported before anything is recorded; recording is owner-agreed.

## Done

The report states what is — measured against a named yardstick, evidence per finding, ranked
by severity — with criteria and a route for each finding, escalations raised rather than
absorbed, and nothing recorded or changed without owner agreement.
