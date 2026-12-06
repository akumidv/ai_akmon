# 0036 — The task model: one id, one label vocabulary, the tracker as the record

- **Status:** Accepted for **D01–D07**. The owner answered each code in session under task A94:
  D-TASK-ID (a) with the short key for the project's own repository, D-TASK-RESOURCE (a), D-TASK-LABELS (a),
  D-TASK-CANONICAL (a), D-A94-TRUNK (a), D-A94-GH-CLIENT (a) with adapters registrable from outside,
  D-A94-STATUS-LABELS (a). D01 was amended by D-TASK-KEY-REF (a) under A89: how the id is written inside a
  number and a name.
- **Owner:** akuminov@gmail.com
- **Amends:** [0034/D08](0034-work-orchestration.md) (the label vocabulary of an evaluation row).
- **Relates:** [decision traces](../design/work-orchestration/decision-traces.md) (`metis`, A88) ·
  [sessions and checkpoints](../design/work-orchestration/sessions-and-checkpoints.md) §3.7 (the brief) ·
  [spec notation](../design/work-orchestration/spec-notation.md) (A89).

## Context

A task is described, analysed and closed in three places that do not meet: the backlog row, the brief and the
specification each have their own parser; an evaluation row joins its call by `call_id` while `metis` joins its ask
by `ask_id`; and the two carry different words for who confirmed an outcome. `metis` learns from what happened to
a task — closed with a merged change, closed without one, reopened, returned with a question — so it needs one id
for the task, one vocabulary for the outcome, and one place where those events are recorded. The owner wants the
logic shared and every tracker an adapter: local files, GitHub first, then GitLab, Jira and others.

## Accepted decision blocks

### D01 — A task has one id, `<resource>:<key>`

`Decision-ID: ADR-0036/D01`

A task is named `<resource>:<key>` — `local:A94`, `github:134`. The same id goes into every evaluation row a call on
that task writes and into the `artifact` field of every `metis` ask about it; `call_id` and `ask_id` stay the keys of
one call and one ask. For the project's own repository the key is the tracker's own number, with no owner or
repository part. A project with several remotes is left open.

*Amended by D-TASK-KEY-REF (a) ([spec notation](../design/work-orchestration/spec-notation.md) §4.3 rule 7): where the
id is written as part of a number — an athlos, a citation, a branch, a folder — the keys of the project's primary
tracker, named in its record, are written bare, and another tracker's carry `<resource>:`; in a branch, folder or
file name the `:` becomes `_` (`_aitna/github_135.1-fix-login`). Data — an evaluation row, a `metis` ask — keeps
the full `<resource>:<key>`.*

### D02 — The project declares its trackers in `.akmon.toml`

`Decision-ID: ADR-0036/D02`

The resource name in an id is declared in the project's committed record, one section per resource:

```toml
[trackers.github]
kind = "github"          # local | github | gitlab | jira
url = "https://github.com/<owner>/<repo>"
token_env = "GITHUB_TOKEN"
```

The record names the environment variable that holds the credential, never the credential. The declaration is
shared, so an id written by one developer reads the same for every other.

### D03 — One outcome-label vocabulary, `metis`'s

`Decision-ID: ADR-0036/D03`

Who confirmed an outcome is one of `owner`, `verifier`, `gate`, `delegate`, or `unlabelled`, ranked as `metis`
ranks them; an outcome inferred by a rule (`outcome:<rule>`) is kept apart and never promotes. The evaluation row
of 0034/D08 takes this vocabulary before its outcome writer (C219) is built.

### D04 — Where a tracker is declared, its issue is the task's record

`Decision-ID: ADR-0036/D04`

When the project declares a tracker, the issue is the canonical record of the task: its description, its status,
its events and the decisions recorded on it. A backlog row that names the same task is a pointer to it. `metis`
reads outcomes from the tracker's events. A project with no tracker keeps the local row and its detail file as the
record.

### D05 — The first result is a GitHub task read, checked and closed into an outcome

`Decision-ID: ADR-0036/D05`

The trunk's first step builds together the task model, the check of its description contract, and the read
adapters for local files and GitHub; it then turns tracker events into outcome rows (C219), then writes to the
tracker, then moves akmon's own backlog (A95). It is met when a task on GitHub, described by the contract, is
checked, closed, and its closing read as an outcome row.

### D06 — An adapter is registered by kind; GitHub is the only one shipped, over REST

`Decision-ID: ADR-0036/D06`

The task logic reaches a tracker only through an adapter found by the resource's `kind` in a registry. akmon
registers its own adapters at the entry point — today `local` and `github` — and a project or a package registers
another kind from outside, by naming it in the resource's declaration, without a change to akmon. The GitHub adapter
talks to the REST API through the standard library, with the token read from the variable `token_env` names. An
unknown kind fails, naming the kinds registered and how to register one.

### D07 — A tracker's labels for `blocked` and `deferred` are declared, with defaults

`Decision-ID: ADR-0036/D07`

A tracker with no state of its own for `blocked` or `deferred` marks it with a label. The resource's declaration
names the label — `blocked_label`, `deferred_label` — and an absent key means a label of the same name, `blocked` or
`deferred`. An open issue with neither label is `active`; a closed one is `done`. An open issue with both labels is
`blocked`.

## Rejected alternatives

- **Joining only through `call_id`** (D-TASK-ID (b)): `metis`'s schema would stay, but a task's outcome would have
  to be spread over its calls by hand; events arrive on the task, not on a call.
- **`owner/repo#134` in every id:** a project handles its own repository's tasks; the full form is noise.
- **The tracker declared in the local layer** (D-TASK-RESOURCE (b)): the same id could point to different
  repositories for different developers.
- **Two label vocabularies with a mapping table** (D-TASK-LABELS (b)): the drift stays for good.
- **The local row canonical, the issue its mirror** (D-TASK-CANONICAL (b)): it works offline, but every event would
  be copied back, and the outcomes `metis` learns from are born in the tracker.
- **The local adapter first, GitHub later** (D-A94-TRUNK (b)): local tasks have no events, so `metis` would have
  nothing to learn from until GitHub.
- **The `gh` command as the GitHub client** (D-A94-GH-CLIENT (b)): less code, but an install and a sign-in on every
  machine, and no pattern for the next tracker.
- **A fixed set of adapters inside akmon:** every new tracker would wait for an akmon release.
- **Fixed label names** (D-A94-STATUS-LABELS (c)): projects name their labels differently.
- **The keys without defaults** (D-A94-STATUS-LABELS (b)): until a project sets them, `blocked` and `deferred` never
  arrive from the tracker.

## Reconsider when

- A project works with several remotes; D01's short key no longer names one
  task.
- Work offline proves frequent enough that a tracker-canonical record blocks it.

## Consequences

- An evaluation row and a `metis` ask gain the task id; their own keys stay.
- `.akmon.toml` gains a `[trackers.<name>]` section; a credential is read from the environment it names.
- C219 is built on D03's vocabulary; the launch's `unlabelled` stays as the "no label yet" value.
- A95 (akmon's own backlog as issues) follows D04 once the GitHub adapter exists.
