# Specification — B8 peira: hypotheses tested before a design

> **Stage: accepted.** Design: [peira](../../design/work-orchestration/peira.md) · [ADR 0034/D18](../../adr/0034-work-orchestration.md). Notation:
> [ADR 0023/D08](../../adr/0023-project-documents-layout.md). The tool ships with its node twin (ADR 0020), so every
> `unit` test has its twin in `js/tools/peira/peira.test.mjs`.

### R1-hypothesis-opened — A hypothesis is opened with its kind, its claim and its bar · ADDED (ADR 0034/D18) · A92.1

The tool SHALL create a hypothesis in the form asked, with a manifest naming its id, kind, status, targets and the
sections its kind requires.

- **R1.1 — a folder is created with its manifest and the kind's sections.** GIVEN `new C300-cache --kind
  experiment --form folder` · THEN `<DEV>/peira/C300-cache/README.md` holds `kind: experiment`, `status:
  shaping` and empty Hypothesis, Bar and Result sections. Test: `unit meta/tests/test_peira.py::test_new_folder`.
- **R1.2 — a file is one Markdown file with the same manifest.** Test: `unit meta/tests/test_peira.py::test_new_file`.
- **R1.3 — an existing id or an unknown kind is refused in one line.** Test: `unit meta/tests/test_peira.py::test_new_refusals`.
- **R1.4 — `list` prints one line per hypothesis:** id, kind, form, status, verdict, targets. Test: `conf meta/conformance/scenarios/tools/peira-list.toml`.

### R2-bar-before-measurement — The bar comes before the first measurement · ADDED (ADR 0034/D18) · A92.1

The check SHALL fail a hypothesis whose `measurements/` holds a file while its bar is empty.

- **R2.1 — a measurement without a bar fails.** Test: `unit meta/tests/test_peira.py::test_bar_before_measurement`.
- **R2.2 — a verdict without a bar fails.** Test: `unit meta/tests/test_peira.py::test_verdict_needs_bar`.

### R3-portable-folder — The folder stays portable and its code stays in `prototype/` · ADDED (ADR 0034/D18) · A92.1

- **R3.1 — code outside `prototype/` fails.** Test: `unit meta/tests/test_peira.py::test_code_only_in_prototype`.
- **R3.2 — a file citing a plan, a checkpoint or a work file fails.** Test: `unit meta/tests/test_peira.py::test_no_local_reference`.
- **R3.3 — a parked hypothesis without `review_when` fails.** Test: `unit meta/tests/test_peira.py::test_parked_needs_event`.
- **R3.4 — the check runs under `[check]`.** Test: `unit meta/tests/test_peira.py::test_registered_in_check_table`.

### R4-graduation-copies — Graduation copies by kind and never overwrites · ADDED (ADR 0034/D18) · A92.2

The tool SHALL preview by default and, with `--apply`, copy each file to the place its kind names, refusing on any
conflict and leaving `prototype/` behind.

- **R4.1 — an experiment leaves as a results document and an index line.** Test: `unit meta/tests/test_peira.py::test_graduate_experiment`.
- **R4.2 — a design leaves into the target's `docs/design/`; the manifest body becomes the design's first
  version.** Test: `unit meta/tests/test_peira.py::test_graduate_design`.
- **R4.3 — a conflict copies nothing.** Test: `unit meta/tests/test_peira.py::test_graduate_conflict`.
- **R4.4 — a refuted hypothesis leaves its verdict in the experiments index, marked refuted.** Test: `unit meta/tests/test_peira.py::test_refuted_kept`.
- **R4.5 — the tool prints the owner's commands and commits nothing.** Test: `conf meta/conformance/scenarios/tools/peira-graduate.toml`.

### R5-line-form-read — The line form is read where it stands · ADDED (ADR 0034/D18) · A92.2

- **R5.1 — a line `H: … · bar: … · verdict: …` in a task row or an athlos's Notes is listed with its source.**
  Test: `unit meta/tests/test_peira.py::test_line_form_listed`.

| Athlos | Requirements |
|---|---|
| A92.1 the manifest, `new`, `list` and the check | R1–R3 |
| A92.2 graduation and the line form | R4, R5 |
