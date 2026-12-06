# B9 — The task model: one way to describe, analyse and close a task, over any tracker

> **Stage: accepted.** Task: A94. Decisions: [ADR 0036](../../adr/0036-the-task-model.md) D01–D07.
> Specification: [task-model.spec.md](../../specs/work-orchestration/task-model.spec.md). Plan: `meta/.ergon/A94-task-model/PLAN.md`.

## 1. The problem

A task is described in one place, analysed in another and closed in a third, and none of them meet:

- the backlog row, its detail file, the stage brief and the specification each have their own reader
  (`tools/tasks/archive.py` and `bin/verify.py` read rows, `tools/park/brief.py` reads a brief, `tools/spec.py` reads a
  specification), and the portable form for a tracker ([pipelines/tasks.md](../../../pipelines/tasks.md) § A task in an
  external tracker) has no reader at all (C229);
- what happened to a task — closed with a merged change, reopened, returned with a question — is nowhere recorded in a
  form `metis` ([decision traces](decision-traces.md)) can learn from;
- whether a task is described well enough to be done is judged by whoever picks it up, and the judgement is lost.

A task written badly costs every stage after it. A model that checks a task's description, records how the task ended
and learns which descriptions led to which ends improves every task that follows, whoever analyses it — an agent or a
person — because both use the same notation.

## 2. Current truth — what is reused

| Piece | Where | Reused as |
|---|---|---|
| the brief's sections and the cold-start test | [sessions-and-checkpoints](sessions-and-checkpoints.md) §3.7 | the description contract (§3.2) |
| the brief's check | `tools/park/brief.py` (`check_brief`, `check_report`) | becomes the contract check's `brief` mode; one code path |
| the portable tracker form | [pipelines/tasks.md](../../../pipelines/tasks.md) § A task in an external tracker | the contract's `portable` mode; the pipeline keeps the reading order and points here |
| the specification and its check | [spec-notation](spec-notation.md), `tools/spec.py` | Done when lists requirement ids; the result is derived from their tests |
| the evaluation row | `tools/model_routing/launch.py`, ADR 0034/D08 | gains the task id (ADR 0036/D01) |
| the outcome labels and late outcomes | [decision traces](decision-traces.md) §4.3, §6, §7.1 | one vocabulary (ADR 0036/D03); `artifact` = the task id |
| the backlog row's format | [pipelines/tasks.md](../../../pipelines/tasks.md), `tools/tasks/archive.py` | the local adapter's reader |

## 3. The model

### 3.0 Units of work — item, epic, task, step

> **Stage: proposed** (D-A94-TASK-UNITS (a), with the owner's amendments). The names below are a proposal; the open
> choices are in §11.

A backlog row is not a task: it is a candidate, written in one line before anyone knows how big it is. Work becomes
a task only when it is described well enough that a session can do it alone (§3.3) — with its scope, its Done when
and, at medium scale and above, its specification. The units follow from that:

| Unit | What it is | Id | Where it lives (local) | Jira | GitHub |
|---|---|---|---|---|---|
| **item** | a backlog row: a candidate, one line, no contract | `A94` | a row of the backlog file | an issue in the backlog — Story, Task or Bug by its kind | an issue |
| **epic** (ergon) | an item taken and laid out as a graph of tasks with its target and criteria | `A94` | `<DEV>/.ergon/A94-<name>/PLAN.md` | an Epic | one issue that describes the whole and links every task in its description; the tasks carry a label `epic:A94` |
| **task** (athlos) | the unit one session takes to its own result; it carries the contract (§3.2) | `A94.1` | `<DEV>/.ergon/A94-<name>/1/ATHLOS.md` | a Task in the Epic | an issue with the label `epic:A94` |
| **step** | one line of a task, checked when done — a scenario id where a specification exists | `R1.1` | a line of the task's file | a checklist line | a task-list line |

- **No sub-tasks.** A task that does not fit one session is split into tasks of its epic, never into sub-tasks: a
  sub-task is hard to carry over to the next iteration and hides the graph. The inside of a task is its steps.
- **The item keeps its id when it is taken.** A medium or large item becomes an epic with the same id, even with a
  single task (`C231` → `C231.1`); a small one (spec-notation §3.1) stays a row and a test that fails before the
  change, with no file.
- **The task's file holds its description.** Front matter carries `spec:` (the specification, when it has one) and
  `scale:`; the body holds the contract's sections in `task` mode, then the steps. For an issue on a tracker the same
  two values are the lines `Spec:` and `Scale:` before the first section; an epic's plan is never read for them
  (D-A94-SPEC-SOURCE (a)). A brief (`brief` mode) is written from the task when a stage is handed on.
- **An epic is local history by default.** `<DEV>/.ergon/` stays out of git, as now (ADR 0022, ADR 0029). A project
  that wants its epics and tasks in its history tracks them: only the plan and the task files enter the index, and
  what a session resumes from — checkpoints, hand-offs, prompts, materials — stays ignored. How a project switches
  this on is open (§11).
- **A tracker adapter translates; the model stays.** Jira has Epic and Task, so the translation is one to one.
  GitHub has only issues: the epic is one issue that describes the whole and links its tasks, and each task carries
  the epic's label; sub-issues are not used. A new tracker is a new translation, not a new model.

What this changes elsewhere, once accepted: the gloss of ADR 0029/D10 ("a task is a backlog row an ergon serves"
becomes "an item is a backlog row; a task is an athlos"), the ids of ADR 0036/D01 (`local:A94.1` names a task,
`local:A94` an item or its epic), the words in `AGENTS.md` and [pipelines/tasks.md](../../../pipelines/tasks.md), and
the local adapter of A94.1, which reads the row, the detail file and the plan today and would read the task's file.

### 3.1 The task record

One value type, read from any tracker:

| Field | What it holds |
|---|---|
| `id` | `<resource>:<key>` — `local:A94`, `github:134` (ADR 0036/D01) |
| `title` | one line |
| `status` | `active`, `blocked`, `deferred`, `done` — the backlog's words; an adapter maps the tracker's own |
| `description` | the contract's sections (§3.2), parsed |
| `spec` | the link to the result specification, when the task has one |
| `scale` | the scale word of [spec-notation](spec-notation.md) §3.1 — which stages the task takes |
| `events` | what happened to it (§3.5), oldest first |
| `decisions` | the decision records written on it (§3.6) |

The record is data and nothing else; the reading, the check and the writing are functions over it.

### 3.2 The description contract — one contract, three modes

The sections are §3.7's, in its order. What a mode requires:

| Mode | Used for | Required | Forbidden |
|---|---|---|---|
| `task` | a backlog task or an issue | Goal, Scope, Done when | — |
| `brief` | one stage handed to a session or a delegate | every §3.7 section, Scope with its checkpoint path | — |
| `portable` | any text a tracker carries | as `task` | a reference another reader cannot open: a local file, a plan, a checkpoint |

Across modes: Done when names requirement ids that resolve in the linked specification, or a gate as
`command → result`; every Open item carries who answers and what the work does until then; a source resolves. The
check names each failure and its fix. `brief.py`'s rules move into this check, and `park` calls it in `brief` mode, so
there is one code path.

### 3.3 Readiness — the first decision point on a task

Before a task is taken: *could a session that never saw the conversation do it from the task alone?* Two halves:

1. **Mechanical** — the contract check in the task's mode. A failure is not ready; nothing is asked of a model.
2. **Judged** — a worker-tier delegate reads the task alone and returns a verdict, `ready` or `not ready`, with the
   questions it would have to ask. The verdict is a call like any other: an evaluation row with the task id, and a
   `metis` ask at the point `task.ready` with `artifact` = the task id.

The ask is labelled later by what happened: the owner's answer (`owner`), or the task's own outcome (§3.5) — a task
judged ready and returned with a question, or reopened, is a miss. These labels are what `metis` learns from, so the
judge improves on the project's own tasks. The same point runs when a person writes the task: the note is the same and
the label is the same.

### 3.4 The result — derived, never stored

The result of a task is its Done when, evaluated: each requirement id with the state of its scenarios' tests
([spec-notation](spec-notation.md) §5.2), each gate with its exit code. The report states it; no record keeps a
"green" mark.

### 3.5 Events become outcomes

An adapter lists a task's events; four of them are outcomes ([decision traces](decision-traces.md) §5–7):

| Event | Outcome |
|---|---|
| closed with a merged change that names the task | `closed-merged` |
| closed with no merged change | `closed-unmerged` |
| reopened | `reopened` |
| returned with a question: a comment by anyone but the task's author while it is open, ending in a question or carrying a `question` label (the label takes precedence) | `questioned` |

Each becomes an outcome row joined by the task id, labelled with ADR 0036/D03's vocabulary: a rule's inference is
`outcome:<rule>` and never promotes; the owner's own action on the tracker is `owner`.

### 3.6 Decisions on the task

A decision taken about a task is written on the task, as a comment in one shape:

```
Decision: D-<code> — <the choice> — <who decided>
```

The adapter harvests these into `decisions`; the decision traces read them from there. A significant decision still
goes to its ADR block ([design-flow](../../../pipelines/design-flow.md) § Decision requests); the comment points to it.

## 4. Trackers as adapters

The logic above knows no tracker. An adapter implements five operations over one resource:

| Operation | Returns or changes |
|---|---|
| `read(id)` | the task record |
| `write_description(task)` | the description, in `portable` mode for a remote tracker |
| `comment(task, text)` | a comment |
| `set_status(task, status)` | the status, mapped to the tracker's |
| `events(id, since)` | the events after a point |

Adapters are found in a registry by kind (ADR 0036/D06): akmon registers `local` and `github` at the entry point, and a
project or a package registers another kind from outside, by naming it in the resource's declaration — a new tracker
needs no akmon release. An unknown kind fails, naming the kinds registered and how to add one.

A resource is declared in `.akmon.toml` (ADR 0036/D02); its `kind` picks the adapter, `url` the place, `token_env` the
environment variable the credential is read from at the entry point. A missing variable fails in one line naming it.

- **local** — the backlog row, its detail file, the ergon. Its events are its status changes; nothing asks or reopens
  it, so it gives `metis` little to learn from (ADR 0036/D05).
- **github** — issues and pull requests through the REST API, over the standard library (ADR 0036/D06). A pull request names its task by the closing keyword
  (`Closes #134`).
- **gitlab, jira** — later, same interface; registered the same way an outside adapter is.

## 5. How it reaches an agent

- The architect writes a task in `task` mode and the orchestrator a brief in `brief` mode; both run the check before
  handing the task on. A task that fails it is rewritten, not explained.
- [pipelines/tasks.md](../../../pipelines/tasks.md) § A task in an external tracker keeps the reading order and points
  to this design for the sections; the specification cycle (A89.2) carries the link to the specification.
- `akmon tool task check <id>` and `akmon tool task ready <id>` are the verbs; `park` calls the first in `brief` mode.

## 6. The trunk and the athloses

The acceptance condition at its coarsest scale (ADR 0036/D05): **a task on GitHub, described by the contract, is
checked, closed, and its closing read as an outcome row.**

- **A94.1** — the record, the contract check in three modes (`brief.py` folded in), the resource declaration, the local
  and GitHub read adapters, the mechanical readiness half.
- **A94.2** — events become outcome rows, with C219 on ADR 0036/D03's vocabulary. The trunk is met here.
- **A94.3** — the judged readiness half: the delegate's verdict as an evaluation row and a `metis` ask.
- **A94.4** — writes: description, comment, status; decision records harvested.
- then A95 — akmon's own backlog as issues.

## 7. Relations

Takes C229 (the tracker-task check) and A43's issues half. Changes A86's brief check into a mode of this one. Feeds A88
(`metis`): the task id as `artifact`, the outcomes, the point `task.ready`. Depends on A89 for the specification link and
on A85 for the evaluation row.

## 8. Grounds

**One record, many adapters.** The logic stays when the tracker changes, and a project with no tracker uses the same
check. *Rejected:* an adapter that also checks — every tracker would grow its own rules.

**The check before the judge.** The mechanical half is free and decides most cases; the model is asked only about a
task that already has its sections.

**Readiness learned, not ruled.** What makes a task ready differs by project; a rule written once would be wrong
somewhere, and labelled outcomes on the project's own tasks are what corrects it.

## 9. Decided

| Code | The owner's answer | Where |
|---|---|---|
| D-TASK-ID, D-TASK-RESOURCE, D-TASK-LABELS, D-TASK-CANONICAL, D-A94-TRUNK | (a) each | ADR 0036 D01–D05 |
| **D-A94-GH-CLIENT** | (a) REST through the standard library; adapters registrable from outside, GitHub the only one shipped now | ADR 0036/D06 |
| **D-A94-QUESTION** | (a) a comment by anyone but the task's author while it is open, ending in a question or carrying a `question` label; the label takes precedence where set | §3.5 |
| **D-A94-TOOL-NAME** | (b) the entry is `tools/task.py`, the verbs `akmon tool task check` and `akmon tool task ready` | §5 |
| **D-A94-STATUS-LABELS** | (a) a tracker's `blocked_label` and `deferred_label` default to `blocked` and `deferred` when absent | ADR 0036/D07 |
| **D-A94-TASK-UNITS** | (a) an item is a backlog row, an epic is an ergon, a task is an athlos in its own file; no sub-tasks; an epic stays local by default and a project may track it; a tracker adapter translates (a GitHub epic is an issue linking its tasks, which carry its label) | §3.0, proposed |
| **D-A94-SPEC-SOURCE** | (a) a task's `spec:` and `scale:` come from its file's front matter, an issue's from `Spec:`/`Scale:` lines before the first section; the epic's plan is not read | §3.0 |
| **D-A94-TWIN** | (b) every part ships with its JavaScript twin, the GitHub adapter included, from the start | specification |

## 10. Open

- **D-A94-ITEM-NAME** — the name of a backlog row. (a) **item** — Scrum's product backlog item: neutral, fits a
  feature, a fix and a chore alike; (b) **story** — familiar, but a story promises a user-facing value and is a
  sibling of Task in Jira, while many rows are chores; (c) **issue** — clashes with GitHub, where an issue is also a
  task and an epic. Leaning (a).
- **D-A94-BACKLOG-FILE** — `meta/TASKS.md` would hold items, not tasks. (a) rename it to `BACKLOG.md` in one change
  with every reader (`tools/tasks/archive.py`, `bin/verify.py`, the local adapter, the pipelines); (b) keep the name
  and say what it holds. Leaning (a), after the names are accepted.
- **D-A94-TRACKED** — how a project puts its epics and tasks into git. (a) a record key, `[tasks] tracked = true`,
  and `akmon sync` writes the narrow ignore lines (plans and task files tracked, session files ignored); (b) a
  documented `.gitignore` pattern the user edits by hand. Leaning (a): one place says what is tracked, and the
  check can read it. Weak spot of tracking at all: checked steps change the task file, so the history carries their
  churn.

## 11. Resume point

Accepted by the owner, with §9 answered. Next: A94.1.
