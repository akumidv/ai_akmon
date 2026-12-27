# Specification — questions to the owner

> **Stage: accepted.** Design: [owner-questions](../design/owner-questions.md). Decisions:
> [ADR 0038](../adr/0038-questions-to-the-owner.md). Notation:
> [ADR 0023/D08](../adr/0023-project-documents-layout.md) — `R<n>` SHALL, scenarios GIVEN / WHEN / THEN, each with its
> test (`unit`, `twin`, `conf`, `live`). The tool and the skill are named `decide`.

### R1-ledger-line-fields — A ledger line carries every field · ADDED (ADR 0038/D07, ADR 0038/D05) · A97.4

`akmon tool decide check <reply>` SHALL read each line under a reply's **Decided** heading and fail, naming the line and
the field, on a line without its code, choice, reason, `source:`, at least one `rejected:` option with its reason,
`confidence:` of `high` or `medium`, or `reversible:`.

- **R1.1 — a whole line passes.** GIVEN a reply whose Decided list holds one line with all seven fields · WHEN it is
  checked · THEN it passes.
  Test: `unit meta/tests/test_decide_ledger.py::test_a_whole_line_passes` (not yet written); `twin`.
- **R1.2 — no rejected option.** GIVEN a line without `rejected:` · WHEN it is checked · THEN it fails, naming the line
  and saying that a point with no real alternative is a gate-0 fact with its source.
  Test: `unit meta/tests/test_decide_ledger.py::test_a_line_without_rejected` (not yet written); `twin`.
- **R1.3 — a low confidence.** GIVEN a line with `confidence: low` · WHEN it is checked · THEN it fails, saying such a
  point goes to the owner.
  Test: `unit meta/tests/test_decide_ledger.py::test_a_low_confidence_line` (not yet written); `twin`.
- **R1.4 — a remembered source.** GIVEN a line whose `source:` names neither a path in the project nor a link · WHEN it
  is checked · THEN it fails, naming the line.
  Test: `unit meta/tests/test_decide_ledger.py::test_a_source_without_record_or_link` (not yet written); `twin`.

### R2-request-item-context — An owner item opens with its context and its gate · ADDED (ADR 0038/D08) · A97.4

The same check SHALL fail a decision item in a reply's `Needed from you` block that has no context line — where the
problem shows and what it is about — or names no gate (`gate 1`, `taste`, `high risk`).

- **R2.1 — an item with context and gate.** GIVEN a decision item with a context line and `gate: taste` · WHEN it is
  checked · THEN it passes.
  Test: `unit meta/tests/test_decide_ledger.py::test_an_item_with_context_and_gate` (not yet written); `twin`.
- **R2.2 — no context.** GIVEN a decision item that starts with its options · WHEN it is checked · THEN it fails,
  naming the code and asking for where the problem shows.
  Test: `unit meta/tests/test_decide_ledger.py::test_an_item_without_context` (not yet written); `twin`.
- **R2.3 — an item carried unchanged.** GIVEN an item whose code and text match an item of the previous reply in the
  same record · WHEN it is checked · THEN it warns that it belongs in the pending list.
  Test: `unit meta/tests/test_decide_ledger.py::test_an_item_carried_unchanged` (not yet written); `twin`.

### R3-authority-never-ledgered — A gate-1 point is never a ledger line · ADDED (ADR 0038/D04, ADR 0038/D12) · A97.4

The check SHALL fail a ledger line whose code is an action (`G-`) or that names a gate-1 class — a publication, a
push, a merge, a credential, a change to an accepted block, a one-by-one class — and name the block it belongs in.

- **R3.1 — an action in the ledger.** GIVEN a Decided line `G-A97-PUSH — …` · WHEN it is checked · THEN it fails,
  naming `Needed from you` → `Act`.
  Test: `unit meta/tests/test_decide_ledger.py::test_an_action_in_the_ledger` (not yet written); `twin`.
- **R3.2 — an accepted block changed.** GIVEN a Decided line whose source is an accepted ADR block and whose choice
  departs from it · WHEN it is checked · THEN it fails as gate 1.
  Test: `unit meta/tests/test_decide_ledger.py::test_a_change_to_an_accepted_block` (not yet written); `twin`.

### R4-blind-check-named — A high-stakes line names its blind reader · ADDED (ADR 0038/D10) · A97.4

A ledger line marked `stakes: high` SHALL carry `checked: <reader>` from a `second_opinion --question` run, and
`(weaker)` after the reader when it was of the producer's own family.

- **R4.1 — no reader.** GIVEN a line with `stakes: high` and no `checked:` · WHEN it is checked · THEN it fails.
  Test: `unit meta/tests/test_decide_ledger.py::test_a_high_stakes_line_without_reader` (not yet written); `twin`.
- **R4.2 — the reader filled in.** GIVEN a high-stakes question file · WHEN `decide blind <file>` runs · THEN it calls
  `second_opinion --question` and writes the reader and its letter into the line.
  Test: `unit meta/tests/test_decide_ledger.py::test_blind_fills_the_reader` (not yet written); `twin`.

### R5-veto-reenters-gates — A vetoed line is kept and replaced · ADDED (ADR 0038/D07) · A97.4

`akmon tool decide veto <code> --reason <text>` SHALL mark the line vetoed in its record, keep it, and refuse a later
line that does not name the vetoed code.

- **R5.1 — the veto kept.** GIVEN a recorded line `D-X` · WHEN it is vetoed · THEN the record holds the line with
  `vetoed: <reason>`.
  Test: `unit meta/tests/test_decide_ledger.py::test_a_veto_is_kept` (not yet written); `twin`.
- **R5.2 — the replacement names it.** GIVEN a vetoed `D-X` · WHEN a line under `D-X` is recorded again · THEN it is
  refused, asking for a new code with `after veto: D-X`.
  Test: `unit meta/tests/test_decide_ledger.py::test_a_replacement_cites_the_veto` (not yet written); `twin`.

### R6-shadow-rates — The shadow cycle counts vetoes per class · ADDED (ADR 0038/D11) · A97.4

`akmon tool decide stats` SHALL print, per ledger class (settled, practice), the lines written, vetoed and reworked, and
whether the class is under its bar (settled ≤ 12%, practice ≤ 9%).

- **R6.1 — a class over its bar.** GIVEN 10 practice lines with 2 vetoed · WHEN stats run · THEN practice shows 20%
  and "stays asked".
  Test: `unit meta/tests/test_decide_ledger.py::test_a_class_over_its_bar` (not yet written); `twin`.

### R7-one-skill-procedure — One skill carries the procedure · ADDED (ADR 0038/D01, ADR 0038/D02, ADR 0038/D06) · A97.5

The skill SHALL hold the framing check, gate 0's sources in order with the external-source rule, gates 1 and 2, and the
two shapes — the ledger line and the request item — and pass the package's skill check.

- **R7.1 — the procedure in order.** GIVEN the skill's body · WHEN it is read · THEN the framing check comes before
  gate 0, and gate 0's five sources come in D03's order.
  Test: `unit meta/tests/test_decide_carriers.py::test_the_skill_holds_the_procedure` (not yet written).
- **R7.2 — it loads where a question is written.** Test: `live` — Claude Code, Codex and Qwen Code, one session each
  in two roles: the skill is loaded before the first `Needed from you` block, judged from the transcript (not yet run).

### R8-carriers-keep-pointers — The other carriers keep a pointer, not the rule · ADDED (ADR 0038/D01) · A97.5

Each of `rules/collaboration.md`, `rules/templates.md`, `rules/unattended.md`, `guardrails/_common.md`,
`pipelines/knowledge-lookup.md`, `pipelines/design-flow.md` and `pipelines/spec-flow.md` SHALL link ADR 0038 or the
skill and SHALL NOT restate the gates.

- **R8.1 — a pointer in each.** GIVEN the seven files · WHEN the carrier test runs · THEN each links the decision or
  the skill.
  Test: `unit meta/tests/test_decide_carriers.py::test_each_carrier_points` (not yet written).
- **R8.2 — the gates said once.** GIVEN the shipped prose · WHEN the carrier test searches for the gate-0 source list
  · THEN it is found only in the skill.
  Test: `unit meta/tests/test_decide_carriers.py::test_the_gates_are_said_once` (not yet written).

### R9-route-point-rule — The routing is a veta point answered by its table · ADDED (ADR 0038/D01, ADR 0038/D13) · A97.3

akmon's host adapter SHALL declare the point `question.route` — answer `choice` of `decide`, `ask`, `taste`, policy
`propose`, stakes `high` — with a `table` rule over the fact `class`: `settled` and `practice` → `decide`, `taste` →
`taste`, any other class → `ask`; and `akmon tool decide route` SHALL send the ask with the facts `class`, `source`,
`action`, the premise and question as `text`, and the task id as `artifact`.

- **R9.1 — settled is decided.** GIVEN a point of class `settled` with an accepted block as source · WHEN it is routed
  · THEN the answer is `decide` and the journal holds the ask with its artifact.
  Test: `unit meta/tests/test_decide_route.py::test_settled_is_decided` (not yet written); `twin`.
- **R9.2 — an unknown class is asked.** GIVEN a point of class `naming-scheme` · WHEN it is routed · THEN the answer
  is `ask`.
  Test: `unit meta/tests/test_decide_route.py::test_an_unknown_class_is_asked` (not yet written); `twin`.
- **R9.3 — the point loads in veta.** GIVEN the shipped point file · WHEN veta loads it · THEN it is accepted: the rule's
  values fit the answer type.
  Test: `unit meta/tests/test_decide_route.py::test_the_point_loads` (not yet written); `twin`.

### R10-rule-holds-for-authority — Gate 1 and the one-by-one classes take the rule's answer · ADDED (ADR 0038/D13, ADR 0038/D04) · A97.3

For a point of class `authority`, an action, or a one-by-one class, the host SHALL use the answer's `rule_answer`
whatever the champion answered; for any other point it SHALL use `answer`, whichever way it moves the rule's answer.

- **R10.1 — a learned decide is overruled.** GIVEN a champion faked to answer `decide` for a point of class
  `architecture` · WHEN it is routed · THEN the route is `ask`, and the reply names the rule.
  Test: `unit meta/tests/test_decide_route.py::test_a_learned_decide_is_overruled` (not yet written); `twin`.
- **R10.2 — elsewhere the champion answers.** GIVEN the same champion for a point of class `practice` · WHEN it is routed
  · THEN the route is the champion's.
  Test: `unit meta/tests/test_decide_route.py::test_elsewhere_the_champion_answers` (not yet written); `twin`.
- **R10.3 — a promoted decide for taste is used.** GIVEN a champion faked to answer `decide` for a point of class
  `taste` · WHEN it is routed · THEN the route is `decide`: a promoted answer may move the rule toward deciding.
  Test: `unit meta/tests/test_decide_route.py::test_a_promoted_decide_for_taste_is_used` (not yet written); `twin`.

### R11-one-by-one-classes — The one-by-one classes are data that only grows · ADDED (ADR 0038/D12) · A97.3

The host SHALL read the one-by-one classes as `architecture`, `security` and every class in the record's `[decide]
one_by_one`, and SHALL refuse a record that tries to remove a shipped one.

- **R11.1 — a project's class is added.** GIVEN `[decide] one_by_one = ["public-api"]` · WHEN a point of class
  `public-api` is routed · THEN it is `ask`, under R10.
  Test: `unit meta/tests/test_decide_route.py::test_a_project_class_is_added` (not yet written); `twin`.
- **R11.2 — a shipped class cannot go.** GIVEN `[decide] one_by_one_remove = ["security"]` or any key that would drop
  a shipped class · WHEN the record is read · THEN it is refused, naming the class.
  Test: `unit meta/tests/test_decide_route.py::test_a_shipped_class_cannot_go` (not yet written); `twin`.

### R12-owner-answers-label — The owner's answers become the point's labels · ADDED (ADR 0038/D13) · A97.3

`akmon tool decide label <code> <event>` SHALL send one `veta.outcome` for the ask of that code: `veto` → `ask`,
source `owner`; `overturned` → `ask`, `owner`; `taste-other` → `taste`, `owner`; `package-accepted` → `decide`,
`owner`; `accepted-as-recommended` → `decide`, `delegate`; and nothing for silence.

- **R12.1 — a veto.** GIVEN a routed ledger line `D-X` · WHEN it is vetoed · THEN veta holds an outcome `ask` from
  `owner` joined to its ask.
  Test: `unit meta/tests/test_decide_route.py::test_a_veto_labels_ask` (not yet written); `twin`.
- **R12.2 — an inferred acceptance is a delegate label.** GIVEN an asked item accepted as recommended with nothing
  added · WHEN it is labelled · THEN the outcome's source is `delegate`, which veta never promotes on (veta
  `docs/spec.md` R15.3).
  Test: `unit meta/tests/test_decide_route.py::test_inferred_acceptance_is_a_delegate_label` (not yet written); `twin`.
- **R12.3 — silence sends nothing.** GIVEN a ledger line never vetoed · WHEN the package is closed without an explicit
  acceptance · THEN no outcome is sent for it.
  Test: `unit meta/tests/test_decide_route.py::test_silence_sends_nothing` (not yet written); `twin`.

### R13-veta-absent-rule — Without veta the same table answers, and says so · ADDED (ADR 0038/D13) · A97.3

Where no veta package is importable, `decide route` SHALL answer by the same table, print "routed by the rule
alone", and send no outcome.

- **R13.1 — no package.** GIVEN an environment without veta · WHEN a point of class `taste` is routed · THEN the route
  is `taste` and the line says "routed by the rule alone".
  Test: `unit meta/tests/test_decide_route.py::test_without_veta_the_table_answers` (not yet written); `twin`.
- **R13.2 — one table.** GIVEN the shipped point file · WHEN the fallback answers every class · THEN it agrees with veta's
  rule on each.
  Test: `unit meta/tests/test_decide_route.py::test_the_fallback_is_the_point_rule` (not yet written); `twin`.

| Athlos | Requirements |
|---|---|
| A97.3 the routing point through veta and its smallest host adapter | R9–R13 |
| A97.4 the ledger and request check | R1–R6 |
| A97.5 the skill and the carriers' pointers | R7, R8 |
