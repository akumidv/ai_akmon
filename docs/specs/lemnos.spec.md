# Specification — lemnos, the general repository

> **Stage: accepted.** Design: [lemnos](../design/lemnos.md) · [ADR 0035](../adr/0035-lemnos-the-general-repository.md). Notation: [ADR 0023/D08](../adr/0023-project-documents-layout.md).
> Every `unit` test has its node twin (ADR 0020).

### R1-archetype-changes-init — The archetype changes what `init` does · ADDED (ADR 0035/D01) · A51.1

`akmon init --archetype lemnos` SHALL skip language detection, the test-runner pin and the product checks, and SHALL
print, not run, the commands that create the remote and register a member.

- **R1.1 — no language, no runner, no product check.** Test: `unit meta/tests/test_lemnos.py::test_init_skips_product`.
- **R1.2 — the remote and member commands are printed, not run.** Test: `conf meta/conformance/scenarios/cli/init-lemnos.toml`.
- **R1.3 — `ARCHETYPES.md` has its card**, personal, no product, no peers. Test: `unit meta/tests/test_lemnos.py::test_archetype_card`.

### R2-one-member-table — One member table, by remote · ADDED (ADR 0035/D02) · A51.1

- **R2.1 — members are named by normalized remote URL;** paths only in the gitignored local record, which never
  overrides a committed relation. Test: `unit meta/tests/test_lemnos.py::test_member_table`.
- **R2.2 — `develop` outside a lemnos is refused.** Test: `unit meta/tests/test_lemnos.py::test_develop_only_in_lemnos`.
- **R2.3 — the table reaches the agent as one pointer line and a lookup.** Test: `unit meta/tests/test_lemnos.py::test_pointer_not_injection`.
- **R2.4 — a relation is one of `develop`, `deliver`, `follow`, `foreign`, `open`;** any other word is refused in one
  line naming it. Test: `unit meta/tests/test_lemnos.py::test_relation_words`.

### R3-judged-by-target — A command is judged by its target's repository · ADDED (ADR 0035/D03) · A51.2

- **R3.1 — an edit in a member from a lemnos session runs the member's guards.** Test: `unit meta/tests/test_lemnos.py::test_guard_by_target`.
- **R3.2 — a `foreign` member's edit is a question.** Test: `unit meta/tests/test_lemnos.py::test_foreign_asks`.
- **R3.3 — ancestor instruction files stay out of a member's session.** Test: `unit meta/tests/test_lemnos.py::test_ancestors_excluded`.
- **R3.4 — the lemnos's own default branch is guarded like any project's:** a commit on it is refused by the
  same rule. Test: `unit meta/tests/test_lemnos.py::test_no_default_branch_exception`.

### R4-starts-in-lemnos — A new project starts in the lemnos and leaves as a copy · ADDED (ADR 0035/D05) · A51.3

- **R4.1 — a `design` hypothesis targets a future remote;** `graduate --to <checkout>` copies its design and
  measurements into the new project and prints the commands for the member entry. Test: `unit meta/tests/test_lemnos.py::test_new_project_graduates`.

| Athlos | Requirements |
|---|---|
| A51.1 the archetype and the member table | R1, R2 |
| A51.2 the guard across repositories (after C1) | R3 |
| A51.3 a new project's path (after A92.2) | R4 |
