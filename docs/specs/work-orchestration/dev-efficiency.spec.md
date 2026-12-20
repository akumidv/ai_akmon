# Specification — B7 development efficiency

> **Stage: accepted.** Design: [dev-efficiency](../../design/work-orchestration/dev-efficiency.md) · [ADR 0034/D16](../../adr/0034-work-orchestration.md).
> Notation: [ADR 0023/D08](../../adr/0023-project-documents-layout.md). A tool or hook that ships has its node twin
> (ADR 0020).

### R1-cost-measured-first — The cost is measured on akmon's own sessions before a package is relied on · ADDED (ADR 0034/D16) · A91.2

The session digest SHALL count, per recorded session, the costs §1 of the design names, and write each as a
measurement row with the command that reproduces it (D-A91-DIGEST-HOME (a)).

- **R1.1 — the digest counts compactions, interrupts, test runs with wall time, stash and revert commands, and
  delegate calls with model, duration, nested waits, tokens and their cost at the tier's price, and the
  delegate's starting context — the inputs of the break-even (P3).** Test: `unit meta/tests/test_session_digest.py::test_counts`.
- **R1.2 — an owner message that relays a prompt or asks for status is counted and marked heuristic.** Test: `unit meta/tests/test_session_digest.py::test_owner_messages`.
- **R1.3 — every row carries the command and the roots that reproduce it.** Test: `unit meta/tests/test_session_digest.py::test_row_reproducible`.

### R2-test-fails-without-change — A test is proven to fail without the change, with the checkout untouched · ADDED (ADR 0034/D16) · A91.3

The `prove` tool SHALL run the named tests at the base revision in a temporary worktree and in the working tree, and
report the pair.

- **R2.1 — a test failing at base and passing with the change is reported proven.** Test: `unit meta/tests/test_prove.py::test_proven`.
- **R2.2 — a test passing at base is refused, naming it.** Test: `unit meta/tests/test_prove.py::test_passes_at_base`.
- **R2.3 — a test that cannot run at base is its own outcome, not a failure.** Test: `unit meta/tests/test_prove.py::test_cannot_run_at_base`.
- **R2.4 — the checkout's index, working tree and stash are unchanged after a run.** Test: `unit meta/tests/test_prove.py::test_checkout_untouched`.

### R3-stash-denied — `git stash` is denied, and the denial names the tool · ADDED (ADR 0034/D16) · A91.3

The commit guard SHALL deny `git stash` and its writing subcommands and allow `stash list` and `stash show`
(D-A91-STASH-SCOPE (a)).

- **R3.1 — `git stash`, `stash push`, `pop`, `apply`, `drop` and `clear` are denied, and the message names `akmon tool prove`.** Test: `unit meta/tests/test_git_commit_guard.py::test_stash_denied`.
- **R3.2 — `stash list` and `stash show` are allowed.** Test: `unit meta/tests/test_git_commit_guard.py::test_stash_read_allowed`.
- **R3.3 — the denied verbs are data in `hooks/hook_core.json`.** Test: `unit meta/tests/test_git_commit_guard.py::test_stash_verbs_are_data`.

### R4-test-rules-owner — The test rules have one owner · ADDED (D-A91-TEST-OWNER (a)) · A91.4

`rules/code.md` § Tests SHALL hold the test rules, and the pre-commit gate and the language profiles SHALL link to it
without restating them (D-A91-TEST-OWNER (a)).

- **R4.1 — the rule "a behaviour change ships with a test" appears in `rules/code.md` only.** Test: `unit meta/tests/test_rule_owners.py::test_test_rule_single_owner`.
- **R4.2 — the always-loaded count after the change stays within its ratchet.** Test: `unit meta/tests/test_always_loaded.py::test_within_ratchet`.
- **R4.3 — a new or changed test that reaches a private name without the marker is reported.** Test: `unit meta/tests/test_private_reach.py::test_unmarked_reach`.

### R5-delegation-default — Delegation stays the default above a measured break-even · MODIFIED (the "atomic" exception of ADR 0004 decision 2 and ADR 0031/D06) · A91.5

The entry file's delegation clause and every carrier of it SHALL keep delegation the default, keep in the session only
a step below the measured break-even, and send noisy output out, in one wording (D-A91-DELEG-WORDING (d)).

- **R5.1 — AGENTS.md, the hook's delegation line and the shipped block carry the same clause.** Test: `unit meta/tests/test_self_wiring.py::test_delegation_clause_in_sync`.
- **R5.2 — the delegation nudge counts only steps above the threshold and names it.** Test: `unit meta/tests/test_delegation_nudge.py::test_counts_above_threshold`.

### R6-targeted-then-full — The suite runs targeted while editing and once in full before a commit · ADDED (ADR 0034/D16) · A91.6

- **R6.1 — the pre-commit gate states the two tiers and links the test rules.** Test: `unit meta/tests/test_rule_owners.py::test_pre_commit_tiers`.
- **R6.2 — a full run over the project's `[test]` time budget is warned by `verify`.** Test: `unit meta/tests/test_verify.py::test_suite_time_budget`.

### R7-consolidation-by-overlap — A consolidation is proposed by coverage overlap and never deletes silently · ADDED (ADR 0034/D16) · A91.7

- **R7.1 — tests covering the same lines and branches are listed as one proposed table test.** Test: `unit meta/tests/test_test_overlap.py::test_groups`.
- **R7.2 — the tool proposes and removes nothing.** Test: `unit meta/tests/test_test_overlap.py::test_read_only`.
- **R7.3 — a consolidation whose coverage decreases is refused.** Test: `unit meta/tests/test_test_overlap.py::test_coverage_kept`.

### R8-data-first-warning — A new public signature with its data after an option is warned · ADDED (ADR 0034/D16) · A91.8

- **R8.1 — a public function added by the change whose first parameter is an option or a spec, with a data parameter after it, is warned.** Test: `unit meta/tests/test_arg_order.py::test_warns`.
- **R8.2 — a declared exception with its reason is not warned.** Test: `unit meta/tests/test_arg_order.py::test_exception`.
- **R8.3 — the check runs under `[check]` and never fails.** Test: `unit meta/tests/test_arg_order.py::test_warn_only`.

### R9-pinned-skill-catalog — An external skill is installed only from a pinned, reviewed catalog entry · ADDED (ADR 0034/D16) · A91.9

- **R9.1 — an entry without a pinned commit, a license or a verdict is refused.** Test: `unit meta/tests/test_skill_catalog.py::test_entry_fields`.
- **R9.2 — `verify` reports an installed copy that drifted from its pin, or one with no entry.** Test: `unit meta/tests/test_skill_catalog.py::test_drift`.

| Athlos | Requirements |
|---|---|
| A91.2 measure first | R1 |
| A91.3 the proof tool and the stash denial | R2, R3 |
| A91.4 test rules | R4 |
| A91.5 when to delegate | R5 |
| A91.6 the test loop | R6 |
| A91.7 consolidation by coverage overlap | R7 |
| A91.8 the argument-order checker | R8 |
| A91.9 the external skill catalog | R9 |
