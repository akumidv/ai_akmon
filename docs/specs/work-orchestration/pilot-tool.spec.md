# Specification — B6 the pilot tool

> **Stage: accepted.** Design: [pilot-tool](../../design/work-orchestration/pilot-tool.md).
> Notation: [ADR 0023/D08](../../adr/0023-project-documents-layout.md) — `R<n>` SHALL, scenarios
> GIVEN / WHEN / THEN, each with its test (`unit`, `twin`, `conf`, `live`).
>
> Renumbered from the previous specification: `R<n>` here is `R<n+20>` there (old R21 and R22 are R1 and R2).
> Test names are unchanged.

### R1-input-refuses — The input half refuses what the policy does not admit · ADDED (ADR 0034/D06) · A90.1

- **R1.1 — `base` → `snapshot` → `gate` builds a frozen input, prints digests and no file body, launches nothing.** Test: `unit meta/tests/test_delegate_pilot.py`; `twin`.
- **R1.2 — the gate proves every case can fail.** Test: `unit meta/tests/test_delegate_pilot.py::test_case_that_cannot_fail_refused`.
- **R1.3 — protected zones come from the source at the pinned commit; a spec narrows, never widens.** Test: `unit meta/tests/test_delegate_pilot.py::test_spec_cannot_widen_zones`.

### R2-return-defects-closed — The return half lands with its defects closed · ADDED (ADR 0034/D07) · A90.2

- **R2.1 — a cited file and line must exist.** Test: `unit meta/tests/test_delegate_pilot_delivery.py::test_cited_file_must_exist`; `twin`.
- **R2.2 — a case id is validated before it is rendered.** Test: `unit meta/tests/test_delegate_pilot_delivery.py::test_case_id_validated`; `twin`.
- **R2.3 — a mixed finding loses its label when its justification is withheld.** Test: `unit meta/tests/test_delegate_pilot_delivery.py::test_mixed_label_withheld`; `twin`.
- **R2.4 — a recipient outside the enum is refused.** Test: `unit meta/tests/test_delegate_pilot_delivery.py::test_recipient_enum`; `twin`.
- **R2.5 — a refusal never echoes unvalidated child text.** Test: `unit meta/tests/test_delegate_pilot_delivery.py::test_refusal_no_echo`; `twin`.

| Athlos | Requirements |
|---|---|
| A90.1 the input half | R1 |
| A90.2 the return half | R2 |
