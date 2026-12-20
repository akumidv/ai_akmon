# Specification — B9 the task model: one way to describe, analyse and close a task

> **Stage: accepted.** Design: [task-model](../../design/work-orchestration/task-model.md) · [ADR 0036](../../adr/0036-the-task-model.md). Notation:
> [ADR 0023/D08](../../adr/0023-project-documents-layout.md). Every part ships with its node twin (ADR 0020,
> D-A94-TWIN (b)), the GitHub adapter included; every `unit` test has its twin in `js/tools/tasks/task.test.mjs`.

### R1-task-resource — A task id names its resource, and the resource is declared · ADDED (ADR 0036/D01, D02) · A94.1

The tool SHALL parse `<resource>:<key>`, resolve the resource from `[trackers.<name>]` in the project's record, and read
the credential only from the environment variable the record names.

- **R1.1 — an id parses into resource and key.** GIVEN `local:A94` and `github:134` · THEN the resources are `local` and
  `github`, the keys `A94` and `134`. Test: `unit meta/tests/test_task_model.py::test_id_parses`.
- **R1.2 — an undeclared resource fails, naming the section to add.** GIVEN `jira:X-1` and no `[trackers.jira]` · THEN it
  fails, naming `[trackers.jira]`. Test: `unit meta/tests/test_task_model.py::test_undeclared_resource`.
- **R1.3 — a missing credential fails in one line, naming the variable.** GIVEN `token_env = "GITHUB_TOKEN"` and no such
  variable · WHEN a GitHub task is read · THEN it fails, naming `GITHUB_TOKEN`. Test: `unit meta/tests/test_task_model.py::test_missing_token`.
- **R1.4 — `local` needs no declaration.** Test: `unit meta/tests/test_task_model.py::test_local_implicit`.
- **R1.5 — an adapter registered from outside is found by its kind** (ADR 0036/D06). GIVEN a resource declaring a kind
  akmon does not ship and the adapter the declaration names · THEN the task is read through it. Test:
  `unit meta/tests/test_task_model.py::test_outside_adapter`.
- **R1.6 — an unknown kind fails, naming the registered kinds and how to register one.** Test:
  `unit meta/tests/test_task_model.py::test_unknown_kind`.

### R2-one-contract-check — One contract check, three modes · ADDED (design §3.2) · A94.1

The check SHALL read a description's sections and fail, naming each problem and its fix, by the mode's rules.

- **R2.1 — `task` mode requires Goal, Scope and Done when.** GIVEN a description with no Done when · THEN it fails,
  naming `Done when`. Test: `unit meta/tests/test_task_check.py::test_task_mode_required`.
- **R2.2 — `brief` mode keeps every rule `brief.py` checks today;** `park` calls the shared check. Test:
  `unit meta/tests/test_task_check.py::test_brief_mode_parity`.
- **R2.3 — `portable` mode fails a reference another reader cannot open.** GIVEN Sources naming
  `meta/.ergon/A94-task-model/PLAN.md` · THEN it fails, naming the reference. Test: `unit meta/tests/test_task_check.py::test_portable_local_reference`.
- **R2.4 — a requirement id in Done when resolves in the linked specification.** GIVEN `R9.1` and a specification with no
  `R9` · THEN it fails, naming both. Test: `unit meta/tests/test_task_check.py::test_done_when_ids_resolve`.
- **R2.5 — an Open item without who answers and the default fails.** Test: `unit meta/tests/test_task_check.py::test_open_needs_default`.
- **R2.6 — sections out of order fail; a section the mode does not know is listed, not failed.** Test:
  `unit meta/tests/test_task_check.py::test_order_and_unknown`.

### R3-local-adapter — The local adapter reads a backlog task · ADDED (design §4) · A94.1

The local adapter SHALL read a row of `TASKS.md`, its detail file when the row links one, and the task's ergon plan, into
one task record.

- **R3.1 — a row becomes a record:** id, title, status and the goal. Test: `unit meta/tests/test_task_local.py::test_row_read`.
- **R3.2 — a linked detail file supplies the description's sections.** Test: `unit meta/tests/test_task_local.py::test_detail_sections`.
- **R3.3 — a task with no row fails, naming the id and the file read.** Test: `unit meta/tests/test_task_local.py::test_unknown_id`.

### R4-github-adapter — The GitHub adapter reads an issue · ADDED (ADR 0036/D04) · A94.1

The GitHub adapter SHALL read an issue of the declared repository into a task record, with the issue's state mapped to
the backlog's status words.

- **R4.1 — an issue becomes a record** from a recorded response. GIVEN a recorded issue `#134` with a body in the
  contract's sections · THEN the record carries its title, status and sections. Test: `unit meta/tests/test_task_github.py::test_issue_read`.
- **R4.2 — open maps to `active`, closed to `done`;** a declared label maps to `blocked` or `deferred`. Test:
  `unit meta/tests/test_task_github.py::test_status_map`.
- **R4.3 — a real issue on the owner's project reads and checks.** Test: `live M<n>`.

### R5-mechanical-readiness — A ready task passes the mechanical half before any model is asked · ADDED (design §3.3) · A94.1

`task ready` SHALL run the contract check in the task's mode first, and SHALL NOT call a model for a task that fails it.

- **R5.1 — a failing task is `not ready` with the check's problems, and no call is made.** Test:
  `unit meta/tests/test_task_ready.py::test_mechanical_first`.

### R6-outcome-rows — A task's events become outcome rows · ADDED (ADR 0036/D03, design §3.5) · A94.2

The adapter SHALL list a task's events, and the outcome writer SHALL turn the four outcome events into rows joined by
the task id, labelled with ADR 0036/D03's vocabulary.

- **R6.1 — closed with a merged change that names the task is `closed-merged`.** GIVEN a recorded closed issue and a merged
  pull request with `Closes #134` · THEN one outcome row `closed-merged` for `github:134`. Test: `unit meta/tests/test_task_outcomes.py::test_closed_merged`.
- **R6.2 — closed with no merged change is `closed-unmerged`.** Test: `unit meta/tests/test_task_outcomes.py::test_closed_unmerged`.
- **R6.3 — reopened is `reopened`.** Test: `unit meta/tests/test_task_outcomes.py::test_reopened`.
- **R6.4 — a question before closing is `questioned`:** a comment by anyone but the author while open, ending in `?`
  or labelled `question`; the label takes precedence (D-A94-QUESTION (a)). Test: `unit meta/tests/test_task_outcomes.py::test_questioned`.
- **R6.5 — an inferred outcome is labelled `outcome:<rule>` and never promotes;** the owner's own action is `owner`. Test:
  `unit meta/tests/test_task_outcomes.py::test_label_sources`.
- **R6.6 — the same event read twice writes one row.** Test: `unit meta/tests/test_task_outcomes.py::test_idempotent`.
- **R6.7 — the trunk: a GitHub task described by the contract is checked, closed, and its closing read as an outcome
  row.** Test: `live M<n>`.

### R7-judged-readiness — The judged readiness half is a recorded call · ADDED (design §3.3) · A94.3

For a task that passes the mechanical half, `task ready` SHALL ask a worker-tier delegate whether a session that never
saw the conversation could do the task from it alone, and SHALL record the verdict as an evaluation row and a `metis`
ask at the point `task.ready` with `artifact` = the task id.

- **R7.1 — the verdict carries `ready` or `not ready` and the questions the delegate would ask.** Test:
  `unit meta/tests/test_task_ready.py::test_verdict_shape`.
- **R7.2 — the evaluation row and the ask both carry the task id.** Test: `unit meta/tests/test_task_ready.py::test_task_id_joined`.
- **R7.3 — a task judged ready and later `questioned` or `reopened` labels the ask a miss.** Test:
  `unit meta/tests/test_task_ready.py::test_outcome_labels_ask`.

### R8-adapters-write — The adapters write, and decisions are harvested · ADDED (design §3.6, §4) · A94.4

The adapters SHALL write a description in `portable` mode, a comment and a status, and SHALL harvest decision comments
into the task record.

- **R8.1 — a description that fails `portable` mode is not written.** Test: `unit meta/tests/test_task_github.py::test_write_checked`.
- **R8.2 — a status write maps back to the tracker's state.** Test: `unit meta/tests/test_task_github.py::test_status_write`.
- **R8.3 — `Decision: D-<code> — <choice> — <who>` comments become decision records;** other comments do not. Test:
  `unit meta/tests/test_task_github.py::test_decisions_harvested`.

| Athlos | Requirements |
|---|---|
| A94.1 the record, the contract check, the resource, the local and GitHub readers, the mechanical readiness | R1–R5 |
| A94.2 events become outcome rows | R6 |
| A94.3 the judged readiness half | R7 |
| A94.4 writes and decision records | R8 |
