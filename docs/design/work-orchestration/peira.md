# B8 — peira: hypotheses tested before a design

> Block of the [work-orchestration track](README.md) · ergon **A92** · specification
> [peira.spec.md](../../specs/work-orchestration/peira.spec.md) · stage 0 of the specification's lifecycle ([spec-notation](spec-notation.md)
> §3) · decision block [ADR 0034/D18](../../adr/0034-work-orchestration.md) · the name:
> [ADR 0008](../../adr/0008-mythological-naming-aitna-akmon-kyklopes.md), amendment "the reservoir gains
> peira". Adapted from the other project's incubator; what is taken and what is not is §9.

## 1. The problem

The owner works as a natural scientist: a hypothesis, then its check, again and again. akmon has no place for
that before a design takes it. A spike has no home, so its code ends in a scratch folder or nowhere; the bar a
result must pass is chosen after the result is seen; a "no" is lost unless someone writes an experiment's
results by hand; and a design for a project that has no repository yet — a new project — has nowhere to live
until `akmon init` runs in a repository that does not exist.

Two things are needed: the stage itself, and a rule for **when** to use it, scaled so a small change does not pay
for a large one's ceremony.

## 2. Current truth — the delta base

| Fact | Owner | Where |
|---|---|---|
| an experiment leaves one results document and an index line; its raw materials stay in its ergon's gitignored `materials/` | ADR 0023/D07 | `meta/experiments/` |
| the experiments index keeps refuted results as findings | `meta/experiments/README.md` | — |
| what never reaches the repository sits under a dotted folder — `<DEV>/.local/`, `<DEV>/.ergon/` | ADR 0028/D01 | — |
| design-flow starts on a material change; a trivial, local one goes to code-flow | `pipelines/design-flow.md` § When | — |
| a task that outgrows a paragraph becomes an ergon | `pipelines/tasks.md`, ADR 0029 | — |
| a general repository, *lemnos*, is reserved and its outline accepted | ADR 0008 (amendment), A51 | [lemnos](../lemnos.md) |
| no spike, prototype or pre-design route; no home for a design whose repository does not exist | — | — |

## 3. What a hypothesis is

One claim, a **bar** written before the first measurement, a probe, and a **verdict**. A bar set after the result
is seen measures nothing; the check refuses a measurement older than its bar (§8). *peira* (πεῖρα, a trial) is
the stage and its folder; the unit in it is still called a hypothesis.

| Kind | For | Its sections | It leaves as |
|---|---|---|---|
| `experiment` | a claim about the world: a performance bar, a library's behaviour, a model's ability, a refactoring on a model | Hypothesis, Bar, Result | `<DEV>/experiments/<id>-<slug>.md` and its index line (D07) |
| `evaluation` | candidates compared: packages, models, approaches | Candidates, Criteria, Verdict | `<DEV>/reviews/<id>-<slug>.md`, and the losers in the design's rejected register |
| `review` | something that exists, studied before it is changed | Scope, Findings | `<DEV>/reviews/<id>-<slug>.md` |
| `design` | a design whose repository cannot hold it yet — a new project, a split of a repository | Scope, Open decisions | `docs/design/<slug>.md` with its specification in the target repository: stage 1 |

**Verdicts:** `confirmed`, `refuted`, `inconclusive`. **Exits:** *graduated* (it leaves as its kind says);
*refuted* — the "no" is kept, as the experiments index already keeps it, so nobody runs it again; *dropped* —
abandoned with no result, the reason in its task row; *parked* — set aside **until an event** (`review_when:
after A85.2`, `when the provider ships streaming`), not a date: akmon's documents carry no dates.

## 4. When — the criteria, and three forms by scale

A change enters peira when **any** of these holds — the *uncertain* row of the scale table
([spec-notation](spec-notation.md) §3.1):

1. the design rests on an assumption not yet checked whose failure would change it;
2. there is a choice among candidates and the criteria can be written before trying them;
3. a design has no repository that can hold it yet — a new project, or a split;
4. something existing must be studied before it is changed, and the study outlives the session.

It does **not** enter when the answer is already in a source or a measurement: grep `MEASUREMENTS.md` and the
experiments index first, look the fact up (the knowledge-lookup pipeline), and only then probe.

The stage scales the same way the specification does — the form follows the size of the question, not of the
project:

| Form | When | What is written | Code |
|---|---|---|---|
| **a line** (small) | a quick check inside a task or an athlos, answered in one sitting | one line in the task row or the athlos's Notes: `H: <claim> · bar: <observable> · verdict: <…> (<evidence>)` | none kept |
| **a file** (medium) | a question that takes more than a sitting, or whose "no" others must find | `<DEV>/peira/<id>-<slug>.md` — the manifest and its sections in one file | none kept |
| **a folder** (large) | a spike or prototype, several measurements, a new project, a split | `<DEV>/peira/<id>-<slug>/` — `README.md` (the manifest), `design/`, `measurements/`, `prototype/` | only in `prototype/`, committed, never graduates |

A line that grows becomes a file; a file that needs code becomes a folder. The step up is the only conversion.

## 5. Where — by the project's situation

| Situation | Where the hypothesis lives | Where it graduates |
|---|---|---|
| **a project akmon is attached to**, the question is its own | its `<DEV>/peira/` | the same project: `experiments/`, `reviews/`, `docs/design/` |
| **a new project**, no repository yet | the developer's *lemnos* (the general repository, [lemnos](../lemnos.md)): `_aitna/peira/<id>-<slug>/`, kind `design`, its target named | the new repository: `akmon init` there, the folder's `design/` and `measurements/` copied into its `docs/design/` and `<DEV>/experiments/`, and the lemnos registers it as a member it *develops* |
| a new project, **no lemnos yet** | the project the developer works from, its target named | as above |
| **a split** of an attached project | the project itself, its targets naming the parts | each part's repository, then the rest into the project's own `docs/` |

**A hypothesis is portable.** Its files cite no plan, checkpoint or local work file — the target repository must
read them — only its task id, or the tracker key a consumer's record names. `<DEV>/peira/` is committed; nothing
under it is ignored. Its raw materials stay where D07 puts them, in its ergon's `<DEV>/.ergon/<id>-<name>/materials/`,
under the dotted folder that marks what never reaches the repository (ADR 0028/D01): an export may hold data a
team must not read, and what the probe showed — commands, versions, numbers — is written into `measurements/`,
so the folder alone is reproducible. A hypothesis that keeps raw material has an ergon; a line or a file with
none keeps none.

## 6. The lifecycle inside one hypothesis

```
new (kind, claim, bar)  →  probe  →  measurement(s)  →  verdict  →  exit
                         ↑______ the bar is fixed before the first measurement
```

Its status is `shaping` or `parked`; its verdict and exit are written in its manifest; the tool reads them. A
*design* hypothesis that graduates becomes the stage-1 design and specification; a refuted *evaluation*
candidate is the design's rejected branch with its evidence.

## 7. Carriers

As the specification's (D-A89-CARRIER (a), [spec-notation](spec-notation.md) §8): the `spec` skill's `explore`
verb opens a hypothesis, and stage 0 of `pipelines/spec-flow.md` owns the rules. The mechanics are a shipped
tool with its JavaScript twin (ADR 0020): `akmon tool peira new <id>-<slug> --kind <kind> [--form line|file|folder]
[--target <repo>]`, `list`, `graduate <id>-<slug> [--to <repo>]` (a preview; `--apply` copies, never overwrites,
deletes or commits, and prints the owner's commands), and the check of §8.

## 8. The check

`akmon tool peira check`, run under `[check]`: a manifest with every field; a kind's sections present; a bar
present before any file in `measurements/`; code only in `prototype/`; no file citing a plan, a checkpoint or a
work file; a parked one with `review_when`; a target that is already a checkout on this machine named as due to
graduate. Each finding names its fix ([rules/code.md](../../../rules/code.md)).

## 9. What is taken from the other project's incubator, and what is not

| Taken | Changed | Left out |
|---|---|---|
| a folder per piece of work in its future repository's layout, so leaving is a copy | named `peira`, not *incubator*: the stage is a trial of a hypothesis | Jira as the only identifier — akmon uses the project's task id, or the tracker the record names |
| the four kinds and their sections; the bar before the first measurement | parking until an **event**, not a date | the workspace root working on its default branch — the lemnos keeps task branches (A51, D-LEMNOS-BRANCH (b)) |
| the exits — graduated, rejected (kept), dropped, parked | three forms by scale — a line and a file below the folder | `materials/` committed — akmon keeps raw material in the ergon, under its dotted folder (D07) |
| `prototype/`, the only place for code, never graduating | the verdict joins akmon's experiments index, which already keeps refuted results | a Rejected ADR for every "no" — the index and the rejected register keep it; an ADR only when the "no" decides an architecture |
| graduation as a preview, then a copy that never overwrites or commits | | |

## 10. Decisions taken

| Code | The owner's answer | Where |
|---|---|---|
| — | the owner's direction: a stage before the ergon, for large changes, scaled for small and medium ones, for new projects and for attached ones; the other project's incubator adapted under another name | this design |
| **D-HYP-NAME** | (a) `peira` — *doxa* → *peira* → *episteme*, opinion tried into knowledge | ADR 0008 (amendment), ADR 0034/D18 |
| **D-HYP-FORMS** | (a) three forms by scale — a line, a file, a folder | ADR 0034/D18, §4 |
| **D-HYP-MATERIALS** | (a) raw materials in the ergon's `materials/`, never committed in the folder; with the owner's rule that what git never holds is dotted (ADR 0028/D01, amended) | ADR 0034/D18, §5 |
| **D-HYP-PARK** | (a) parking until an event, not a date | ADR 0034/D18, §3 |

## 11. Open

None.

## 12. Resume point

**Written:** this design; the [specification](../../specs/work-orchestration/peira.spec.md) (accepted). **Built:** nothing. A92.1 is the
manifest, `new`, `list` and the check; A92.2 graduation and the line form.
