# Specification — B4 the decision module

> **Stage: accepted.** Design: [decision-module](../../design/work-orchestration/decision-module.md) (the target: a separable
> module, akmon its first host). Notation: [ADR 0023/D08](../../adr/0023-project-documents-layout.md) —
> `R<n>` SHALL, scenarios GIVEN / WHEN / THEN, each with its test (`unit`, `conf`, `twin`, `live`). Tests are named
> as they will sit in the module's own suite (`metis/tests/`) or in akmon's host adapter
> (`meta/tests/test_metis_host*.py`). Every requirement holds for both implementations (design §8.3, D-DM-TWIN (b)):
> a `unit` test names the Python suite and has its node twin in `metis/js/`, and the `twin` leg is R16.

### R1-json-contract — The contract is JSON named by kind, validated at the boundary · ADDED (ADR 0034/D13) · A88.1

The module SHALL take `metis.ask` and `metis.outcome`, return `metis.answer` or `metis.error`, refuse a kind it
does not know, and ignore a field it does not know.

- **R1.1 — an ask round-trips through the CLI.**
  GIVEN a point with a rule and an ask on stdin · WHEN `metis ask --config C` runs · THEN stdout is one
  `metis.answer` that validates against `schemas/answer.schema.json`, with `rule_answer` and `deciders`.
  Test: `unit metis/tests/test_contract.py::test_cli_round_trip`.
- **R1.2 — an unknown kind is refused.** GIVEN `"schema": "metis.question"` · THEN `metis.error` naming the
  kind, exit non-zero. Test: `unit metis/tests/test_contract.py::test_unknown_kind_refused`.
- **R1.3 — an absent `ask_id` is made and returned.** Test: `unit metis/tests/test_contract.py::test_ask_id_made`.
- **R1.4 — the library API and the CLI give the same answer.** Test: `unit metis/tests/test_contract.py::test_api_equals_cli`.
- **R1.5 — an unknown field is ignored.** GIVEN a `metis.ask` with an extra field `"priority": "high"` · THEN the
  same `metis.answer` as without it. Test: `unit metis/tests/test_contract.py::test_unknown_field_ignored`.

### R2-one-configuration-file — One configuration file; nothing read of the module's own accord · ADDED (ADR 0034/D13) · A88.1

- **R2.1 — paths are relative to the configuration file.** GIVEN a config in `/x/conf/` with `doxa = "r"` · WHEN an
  ask runs from another directory · THEN the journal is in `/x/conf/r/`. Test: `unit metis/tests/test_config.py::test_relative_paths`.
- **R2.2 — a point naming a model the registry lacks is refused at load.** Test: `unit metis/tests/test_config.py::test_unknown_model_refused_at_load`.
- **R2.3 — a secret is read only from the named environment variable, and never written to the journal.** Test: `unit metis/tests/test_config.py::test_secret_by_env_name`.
- **R2.4 — a decider that cannot answer the point's type is refused at load.** Test: `unit metis/tests/test_config.py::test_answer_type_checked`.

### R3-rule-always-holds — The rule always holds · ADDED (ADR 0034/D10) · A88.1

A point SHALL answer with its rule whenever its champion is absent, unconfigured, over budget or failing.

- **R3.1 — remote champion times out.**
  GIVEN `review.finding_real` with a decision-model champion that times out · WHEN asked · THEN the rule answers
  and the journal records the deferral.
  Test: `unit metis/tests/test_engine.py::test_rule_holds_on_timeout`.
- **R3.2 — the core runs under a bare interpreter.** GIVEN no third-party package installed · WHEN a point with a
  rule and lexical kNN is asked · THEN it answers. Test: `unit metis/tests/test_engine.py::test_core_standard_library_only`.

### R4-bounded-deciders — Several deciders, bounded by cost · ADDED (ADR 0034/D10) · A88.1, A88.2

The champion SHALL answer every ask; challengers SHALL run in shadow within the point's sampling rate and the
ask's and the session's budget, and every skip SHALL be listed in the answer and the journal.

- **R4.1 — local challengers always run.** Test: `unit metis/tests/test_engine.py::test_local_challengers_every_ask`.
- **R4.2 — a remote challenger over budget is skipped and listed.** Test: `unit metis/tests/test_engine.py::test_budget_skip_listed`.
- **R4.3 — lexical kNN answers from labelled cases, standard library only.**
  GIVEN five labelled cases · WHEN a near-duplicate of one is asked · THEN lexical kNN answers its label with the
  vote share. Test: `unit metis/tests/test_knn.py::test_lexical_knn`.
- **R4.4 — embedding kNN uses cached vectors.** GIVEN an embedding model faked to count calls · WHEN the same case
  is asked twice · THEN one embedding call. Test: `unit metis/tests/test_knn.py::test_embedding_cache`. · A88.2
- **R4.5 — embedding kNN, live.** Test: `live` — one embedding model probed; its row names the model. · A88.2
- **R4.6 — every answer type is answered.** GIVEN one point per type (`choice`, `binary`, `number`, `probability`,
  `ranking`) and a decider for each · THEN each answer validates against its type. Test: `unit metis/tests/test_engine.py::test_answer_types`.

### R5-failure-defers — A failure is a deferral for that ask, not a verdict for the run · MODIFIED (the other project's probe-once rule) · A88.1

- **R5.1.** GIVEN a remote decider that fails once and then answers · WHEN ten asks run · THEN nine answers come from
  it; the circuit-breaker opens only after its consecutive-failure limit and closes after its pause.
  Test: `unit metis/tests/test_engine.py::test_failure_is_per_ask`.

### R6-journal-joins-outcome — The journal joins the outcome by `ask_id` and stores no case · ADDED (D-A89-3-GROUND-DM6 (b)) · A88.1

- **R6.1 — three asks, three lines, each with the state hash and every decider's answer.** Test: `unit metis/tests/test_journal.py::test_journal_lines`.
- **R6.2 — no line holds the case text or its features.** Test: `unit metis/tests/test_journal.py::test_journal_has_no_case`.
- **R6.3 — an outcome labels its ask; a numeric outcome carries its value.** Test: `unit metis/tests/test_journal.py::test_outcome_labels_ask`.
- **R6.4 — a torn last line is ignored.** Test: `unit metis/tests/test_journal.py::test_torn_tail`.

### R7-closed-adapters — The registry reaches every model through a closed set of adapters · ADDED (ADR 0034/D13) · A88.2

- **R7.1 — `process`: a command in another language answers.** GIVEN a model whose command is a shell script that
  echoes an answer · WHEN asked · THEN its answer is listed. Test: `unit metis/tests/test_adapters.py::test_process_adapter`.
- **R7.2 — `http`: a local fake server answers; a timeout is a deferral.** Test: `unit metis/tests/test_adapters.py::test_http_adapter`.
- **R7.3 — `launcher`: the host's launcher receives the prompt and its text is parsed into the type; unparsable
  text is a deferral.** Test: `unit metis/tests/test_adapters.py::test_launcher_adapter` (launcher faked).
- **R7.4 — `library`: an object passed to `Engine` answers; no adapter is loaded by name.** Test: `unit metis/tests/test_adapters.py::test_library_adapter_explicit`.
- **R7.5 — the built-in kinds `linear` and `probabilistic` fit and answer under a bare interpreter.** Test: `unit metis/tests/test_models.py::test_linear_and_probabilistic`.

### R8-review-cycle-parameters — Parameters change only in the review cycle · MODIFIED (design R8 "rows never create a binding") · A88.3

- **R8.1 — a thousand asks change nothing.** Test: `unit metis/tests/test_review.py::test_asks_do_not_train`.

### R9-external-labels-promote — Only external labels promote; a trusted verifier is external · ADDED (ADR 0034/D11) · A88.3

- **R9.1 — self-graded evidence does not promote.** GIVEN a challenger that beats the champion only on `delegate`
  outcomes · WHEN the review runs · THEN no promotion is proposed, and the report names the label source.
  Test: `unit metis/tests/test_review.py::test_delegate_labels_do_not_promote`.
- **R9.2 — a challenger the exact McNemar test finds better on the holdout is proposed** (design §7.2).
  GIVEN a closed point whose champion and challenger differ on 10 gate-labelled holdout cases · WHEN the challenger
  is right on 9 of them · THEN a promotion is proposed with `b = 9`, `c = 1` and the p-value; WHEN on 8 · THEN none
  is. Test: `unit metis/tests/test_review.py::test_promotion_proposed`.
- **R9.3 — a verifier the configuration trusts promotes; an untrusted one does not.** Test: `unit metis/tests/test_review.py::test_verifier_trust`.
- **R9.4 — a numeric point is scored by error against the observed value.** Test: `unit metis/tests/test_review.py::test_numeric_scoring`.
- **R9.5 — two versions that answer alike on every holdout case propose nothing.** GIVEN a challenger whose
  answers equal the champion's on every case · WHEN the review runs · THEN no proposal is written and the report
  says the versions never disagree. Test: `unit metis/tests/test_review.py::test_no_disagreement_no_proposal`.
- **R9.6 — a numeric challenger is better when the bootstrap interval of its error difference lies below zero.**
  GIVEN a seed in the configuration · WHEN the review runs twice · THEN both reports give the same interval, and a
  proposal only when it lies below zero. Test: `unit metis/tests/test_review.py::test_numeric_bootstrap`.
- **R9.7 — several challengers are corrected by Holm's method; one artifact counts once.** GIVEN two challengers
  with raw p-values `0.03` and `0.04`, and a task that asked the point three times · WHEN the review runs · THEN
  neither is proposed, and the task counts as one case. Test: `unit metis/tests/test_review.py::test_holm_and_one_case_per_artifact`.
- **R9.8 — a refit of the champion takes the same test.** GIVEN a closed point whose champion is refitted in the
  review, and the refit differs from the current version on 10 holdout cases · WHEN the refit is right on 8 of them
  · THEN it is neither applied nor proposed, and the report gives `b = 8`, `c = 2` and the p-value. Test: `unit metis/tests/test_review.py::test_refit_is_a_challenger`.

### R10-policy-decides — The policy decides apply or propose · ADDED (ADR 0034/D11, ADR 0034/D19) · A88.3

- **R10.1 — `auto`: applied, one notice with old → new and the numbers.** Test: `unit metis/tests/test_review.py::test_auto_applies_with_notice`.
- **R10.2 — `propose`: nothing applied; a proposal with an id is written.** Test: `unit metis/tests/test_review.py::test_propose_writes_proposal`.
- **R10.3 — a hand-written point is `propose` whatever its file says.** Test: `unit metis/tests/test_review.py::test_hand_written_point_proposes`.
- **R10.4 — rollback restores the previous parameters version.** Test: `unit metis/tests/test_review.py::test_rollback`.
- **R10.5 — an automatic change is verified by its stakes** (D-ORCH-AUTO-VERIFY (c)).
  GIVEN an `auto` point that beats its champion · WHEN its stakes are `low` · THEN the holdout gate alone decides;
  WHEN `high` · THEN a second opinion from another model family is also asked, and a disagreement turns the change
  into a proposal. Test: `unit metis/tests/test_review.py::test_auto_verify_by_stakes` (second opinion faked).
- **R10.6 — a threshold change is always a proposal, and names the automatic option.** GIVEN an `auto` point and a
  new threshold that raises precision and lowers recall · WHEN the review runs · THEN a proposal is written with
  precision and recall at both thresholds and their 95% intervals, nothing is applied, and its last line names the
  option of a declared measure applied by `auto`. Test: `unit metis/tests/test_review.py::test_threshold_always_proposes`.
- **R10.7 — a worse calibration turns an automatic change into a proposal** (D-DM-CALIBRATION-GUARD (a)). GIVEN an
  `auto` point whose challenger passes the test, and whose Brier difference has a 95% interval wholly above zero ·
  WHEN the review runs · THEN nothing is applied, and a proposal is written that names the calibration; WHEN the
  interval holds zero · THEN the change applies. Test: `unit metis/tests/test_review.py::test_calibration_guard`.

### R11-one-line-reminder — The reminder is one line per session · ADDED (ADR 0034/D11) · A88.3, A88.4

- **R11.1.** GIVEN `review.finding_real` with 40 new labelled outcomes and an undecided proposal · WHEN `metis
  status` runs · THEN one line names the point and the command; an ask never prints it.
  Test: `unit metis/tests/test_review.py::test_status_line`.
- **R11.2 — akmon prints it at session start, once.** Test: `unit meta/tests/test_metis_host.py::test_reminder_once_per_session`; `conf meta/conformance/scenarios/cli/session-start-metis-reminder.toml`. · A88.4

### R12-stores-by-level — Stores by level: `doxa` local, `episteme` by scope · ADDED (D-ORCH-STORE (a)) · A88.4

- **R12.1 — journals, outcomes and caches are written only in the `doxa` store.** Test: `unit metis/tests/test_stores.py::test_raw_material_local`.
- **R12.2 — read precedence `doxa` → project `episteme` → user `episteme` → shipped, per point.** Test: `unit metis/tests/test_stores.py::test_precedence`.
- **R12.3 — a `user`-scoped point writes parameters to the user `episteme`, a `project`-scoped one to the project `episteme`.** Test: `unit metis/tests/test_stores.py::test_scope_targets`.
- **R12.4 — akmon's host adapter maps the stores to ADR 0034/D04's levels.** Test: `unit meta/tests/test_metis_host.py::test_store_mapping`.

### R13-bundle-travels — The bundle travels; an import binds nothing · ADDED (ADR 0034/D05) · A88.4

- **R13.1 — exported from one checkout, read in another.** Test: `unit metis/tests/test_stores.py::test_bundle_roundtrip`.
- **R13.2 — an import changes no champion and no eligibility.** Test: `unit metis/tests/test_stores.py::test_import_is_evidence`.

### R14-module-separable — The module is separable · ADDED (ADR 0034/D13) · A88.1, A88.4

- **R14.1 — it imports nothing from akmon.** GIVEN the module's sources · THEN no import names `akmon`, `tools` or a
  path outside `metis/`. Test: `unit metis/tests/test_separation.py::test_no_host_import`.
- **R14.2 — its suite runs alone.** GIVEN a copy of `metis/` outside the akmon tree · WHEN its tests run · THEN they
  pass. Test: `unit meta/tests/test_metis_host.py::test_module_suite_runs_alone`. · A88.4
- **R14.3 — without the module, every akmon point answers with its rule.** GIVEN the module not installed · WHEN
  akmon's node or Python side asks `route.target` · THEN the style's rule answers.
  Test: `unit meta/tests/test_metis_host.py::test_absent_module_rule_answers`; `conf meta/conformance/scenarios/tools/metis-absent.toml`. · A88.4

### R15-later-labelling — An unlabelled ask can be labelled later, by a labeller outside the module · ADDED (ADR 0034/D13) · A88.3

The module SHALL list every ask with no outcome, with its `artifact`, and SHALL join an outcome to its ask whenever it
comes, ranking repeated outcomes by source.

- **R15.1 — the pending list.** GIVEN five asks, two with outcomes, one with a `artifact` · WHEN `metis pending` runs
  · THEN three `metis.pending` lines, the one with a `artifact` carrying it. Test: `unit metis/tests/test_labeller.py::test_pending_lists_unlabelled`.
- **R15.2 — a late outcome joins.** GIVEN an ask journalled before a hundred others · WHEN its outcome comes ·
  THEN the review counts it. Test: `unit metis/tests/test_labeller.py::test_late_outcome_joins`.
- **R15.3 — the stronger source wins; an inferred label never promotes.** GIVEN a `delegate` outcome and then a
  `verifier` one for the same ask · THEN the review uses the `verifier` label; GIVEN only `delegate` labels ·
  THEN no promotion. Test: `unit metis/tests/test_labeller.py::test_source_precedence`.
- **R15.4 — a dispute is left out and listed.** GIVEN `owner` and a trusted `verifier` disagreeing on one ask ·
  THEN the review leaves it out and names it. Test: `unit metis/tests/test_labeller.py::test_disputed_ask_listed`.

### R16-twins-answer-alike — Two implementations answer alike · ADDED (D-DM-TWIN (b)) · A88.1–A88.4

- **R16.1 — the conformance corpus passes on both command lines.** GIVEN every scenario in `metis/conformance/` ·
  WHEN it runs against `metis` from the Python package and from the node package · THEN both pass, or the
  difference is a recorded divergence. Test: `twin metis/conformance/`.
- **R16.2 — one material.** GIVEN asks and outcomes journalled by one implementation · WHEN the other runs the
  review · THEN it reads them and proposes the same change. Test: `twin metis/conformance/stores/cross-read.toml`.
- **R16.3 — the node core needs no package.** GIVEN no npm dependency installed · WHEN a point with a rule and
  lexical kNN is asked through the node command line · THEN it answers (the twin of R3.2). Test:
  `unit metis/js/engine.test.mjs::core needs no package`.

| Athlos | Requirements |
|---|---|
| A88.1 the core: contract, configuration, rule, lexical kNN, engine, journal, CLI, separation | R1–R3, R4.1–R4.3, R4.6, R5, R6, R14.1, R16 for each |
| A88.2 the registry and its adapters: process, http, launcher, library, embedding kNN, linear, probabilistic | R4.4, R4.5, R7, R16 for each |
| A88.3 the review cycle: scores, verifiers, policy and its verification, notice, status, rollback, the pending list and late labels | R8–R10, R11.1, R15, R16 for each |
| A88.4 stores, bundle, and akmon as a host | R11.2, R12, R13, R14.2, R14.3, R16 for each |
