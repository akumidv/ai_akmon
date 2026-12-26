"""Unit tests for the akmon layout verifier (``verify``).

A ``_make_project`` helper builds a fully compliant throwaway tree (clean strict run), and
each test mutates one thing to assert the matching finding. Nothing touches the real repo.

Run from the akmon root::

    python3 -m pytest tests
"""

from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

import pytest
import session_start_text
import sync
import verify

from akmon import _init
from common import always_loaded
from common.codex_hooks import CodexProtocolError, expected_codex_hooks
from common.findings import exit_code, render

AGENTS_MD = """# AGENTS.md

## Dev layer — akmon

Model: `_aitna/akmon/README.md`. Archetype: `ARCHETYPES.md`. Roles:
`_aitna/akmon/roles/`. Read `_aitna/memory` at session start.

The owner verifies consequential decisions recorded in ADRs. D5 is always-on. Secrets come from `.env`.
Delegation is the default.
Skills live in `_aitna/skills/` and root `skills/`; generated vendor skill stubs are pointers only.
"""

CI_YML = """name: CI
on: [push]
jobs:
  checks:
    runs-on: ubuntu-latest
    steps:
      - run: python3 _aitna/akmon/bin/sync.py --check
      - run: python3 _aitna/akmon/bin/verify.py --strict
"""

GITIGNORE = "*.env\n!*.env.example\n"

CHANGELOG_MD = "# Changelog\n\n## Unreleased\n\n### Added\n- fixture\n"

SKILL_MD = """---
name: demo
description: Demonstrates the akmon skill contract. Use for verifier fixture coverage.
metadata:
  owner: akmon
---

# demo
"""


def _write(path: Path, text: str = "x\n") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(tmp_path: Path) -> Path:
    root = tmp_path
    _write(root / "AGENTS.md", AGENTS_MD)
    _write(root / "_aitna" / "TASKS.md")

    ks = root / "_aitna" / "akmon"
    for rel in (
        "README.md",
        "BOOTSTRAP.md",
        "ARCHETYPES.md",
        "CHANGELOG.md",
        "MODEL.md",
        "CAPABILITIES.md",
        "roles/README.md",
        "roles/review.md",
        "roles/architect.md",
        "roles/engineer.md",
        "agents/README.md",
        "agents/agents.json",
        "agents/development.md",
        "agents/learning.md",
        "agents/release.md",
        "guardrails/_common.md",
        "rules/collaboration.md",
        "rules/templates.md",
        "rules/unattended.md",
        "rules/code.md",
        "pipelines/pre-commit.md",
        "pipelines/code-flow.md",
        "pipelines/design-flow.md",
        "pipelines/release.md",
        "pipelines/tasks.md",
        "bin/sync.py",
        "bin/verify.py",
        *(f"hooks/{name}" for name in verify.wired_hook_scripts()),
        "tools/model_routing/routing.py",
        "tools/model_routing/init.py",
        "tools/model_routing/second_opinion.py",
    ):
        text = CHANGELOG_MD if rel == "CHANGELOG.md" else "x\n"
        _write(ks / rel, text)
    _write(
        ks / "tools" / "model_routing" / "registry.json",
        """{
  "anthropic": {
    "selection_policy": {
      "available_order": "weakest-to-strongest",
      "worker": "lowest",
      "mid": "next-after-worker",
      "reasoner": "highest",
      "orchestrator_floor": "highest"
    },
    "carrier": "claude",
    "semantic_fallback": {
      "worker": "worker",
      "mid": "mid",
      "reasoner": "strongest",
      "orchestrator": "strongest"
    }
  },
  "openai": {
    "selection_policy": {
      "available_order": "weakest-to-strongest",
      "worker": "lowest",
      "mid": "next-after-worker",
      "reasoner": "highest",
      "orchestrator_floor": "highest"
    },
    "carrier": "codex",
    "semantic_fallback": {
      "worker": "worker",
      "mid": "mid",
      "reasoner": "strongest",
      "orchestrator": "strongest"
    }
  },
  "second_opinion_policy": {
    "ladder": ["claude", "codex:sol"],
    "families": {"claude": "Claude", "gpt": "GPT", "qwen": "Qwen", "gemini": "Gemini"}
  },
  "providers": {
    "claude": {
      "operation": "review",
      "model_flag": "--model {model}",
      "family": "claude",
      "report_dir": ".claude/second-opinion/"
    },
    "codex": {
      "operation": "review",
      "model_flag": "--model {model}",
      "family": "gpt",
      "report_dir": ".codex/second-opinion/"
    }
  }
}
""",
    )

    # an agent charter that links a akmon role
    _write(root / "_aitna" / "agents" / "development" / "README.md", "See `_aitna/akmon/roles/engineer.md`.\n")

    # a skill (so check_skills is ok, not warn)
    _write(ks / "skills" / "demo" / "SKILL.md", SKILL_MD)

    # memory index mentioning its one memory file
    _write(root / "_aitna" / "memory" / "note.md", "fact\n")
    _write(root / "_aitna" / "memory" / "README.md", "# Memory\n- note.md\n")

    _write(root / ".gitignore", GITIGNORE)
    _write(ks / ".gitignore", "__pycache__/\n*.env\n!*.env.example\n")
    _write(root / ".github" / "workflows" / "ci.yml", CI_YML)

    # generated pointers must match sync output
    files, _ = sync._planned_files(root)
    sync._apply(files, write=True)
    return root


def _levels(findings) -> set[str]:
    return {finding.severity for finding in findings}


def _messages(findings, level: str) -> list[str]:
    return [finding.message for finding in findings if finding.severity == level]


# --------------------------------------------------------------------------------------
# clean tree
# --------------------------------------------------------------------------------------


def test_compliant_project_has_no_errors_or_warnings(tmp_path):
    root = _make_project(tmp_path)
    verifier = verify.Verifier(root)
    verifier.run()
    assert "error" not in _levels(verifier.findings), _messages(verifier.findings, "error")
    assert "warn" not in _levels(verifier.findings), _messages(verifier.findings, "warn")


def test_main_strict_passes_on_compliant_project(tmp_path):
    root = _make_project(tmp_path)
    assert verify.main(["--project-root", str(root), "--strict"]) == 0


# --------------------------------------------------------------------------------------
# model-routing registry — reasoner policy (C26): the checker drifted from the live
# registry (asserted reasoner=="highest" only) after ADR 0005/0006 made it dynamic
# (reasoner=="orchestrator"), silently red-lining every verify-touching CI leg. Test
# against the *live* registry, not just a fixture that happens to still say "highest".
# --------------------------------------------------------------------------------------

_AKMON_ROOT = Path(__file__).resolve().parents[2]


def test_live_registry_reasoner_policy_passes_the_checker():
    import json

    registry = json.loads((_AKMON_ROOT / "tools" / "model_routing" / "registry.json").read_text(encoding="utf-8"))
    verifier = verify.Verifier(_AKMON_ROOT)
    verifier._check_model_routing_registry(registry)
    errors = _messages(verifier.findings, "error")
    assert not errors, errors


def test_reasoner_policy_accepts_dynamic_orchestrator_value(tmp_path):
    root = _make_project(tmp_path)
    registry_path = root / "_aitna" / "akmon" / "tools" / "model_routing" / "registry.json"
    import json

    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    for vendor in ("anthropic", "openai"):
        registry[vendor]["selection_policy"]["reasoner"] = "orchestrator"
    registry_path.write_text(json.dumps(registry), encoding="utf-8")

    verifier = verify.Verifier(root)
    verifier.run()
    assert "error" not in _levels(verifier.findings), _messages(verifier.findings, "error")


def test_reasoner_policy_rejects_unknown_value(tmp_path):
    root = _make_project(tmp_path)
    registry_path = root / "_aitna" / "akmon" / "tools" / "model_routing" / "registry.json"
    import json

    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    registry["anthropic"]["selection_policy"]["reasoner"] = "lowest"
    registry_path.write_text(json.dumps(registry), encoding="utf-8")

    verifier = verify.Verifier(root)
    verifier.run()
    errors = _messages(verifier.findings, "error")
    assert any("semantic selection_policy" in message for message in errors), errors


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"harness_rungs": []}, "harness_rungs must be a non-empty list of unique non-empty strings"),
        ({"harness_rungs": ["a", "a"]}, "harness_rungs must be a non-empty list of unique non-empty strings"),
        ({"harness_rungs": ["a", ""]}, "harness_rungs must be a non-empty list of unique non-empty strings"),
        ({"harness_rungs": "a"}, "harness_rungs must be a non-empty list of unique non-empty strings"),
        ({"auditor_only_rungs": "z"}, "auditor_only_rungs must be a list of strings"),
        ({"auditor_only_rungs": [1]}, "auditor_only_rungs must be a list of strings"),
        ({"auditor_only_rungs": ["opus"]}, "auditor_only_rungs must not repeat a harness_rungs alias"),
    ],
)
def test_registry_ladder_shape_is_checked(change, message):
    import json

    registry = json.loads((_AKMON_ROOT / "tools" / "model_routing" / "registry.json").read_text(encoding="utf-8"))
    registry["anthropic"].update(change)
    verifier = verify.Verifier(_AKMON_ROOT)
    verifier._check_model_routing_registry(registry)
    assert f"model-routing anthropic {message}" in _messages(verifier.findings, "error")


def test_registry_without_a_committed_ladder_is_still_valid():
    import json

    registry = json.loads((_AKMON_ROOT / "tools" / "model_routing" / "registry.json").read_text(encoding="utf-8"))
    del registry["anthropic"]["harness_rungs"]
    del registry["anthropic"]["auditor_only_rungs"]
    verifier = verify.Verifier(_AKMON_ROOT)
    verifier._check_model_routing_registry(registry)
    assert not [f for f in verifier.findings if f.code == "routing.ladder" and f.target.endswith("#anthropic")]
    assert not _messages(verifier.findings, "error")


# --------------------------------------------------------------------------------------
# USE-surface isolation (ADR 0003 §6): the surface must not name dev artifacts
# --------------------------------------------------------------------------------------


def _use_doc(root: Path) -> Path:
    return root / "_aitna" / "akmon" / "roles" / "architect.md"


def _isolation_errors(verifier) -> list[str]:
    return [m for m in _messages(verifier.findings, "error") if "development artifacts" in m]


def test_numbered_adr_citation_is_isolation_error(tmp_path):
    root = _make_project(tmp_path)
    _use_doc(root).write_text("# architect\n\nLocked in ADR 0001.\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("cites ADR 0001" in m for m in _isolation_errors(verifier))


def test_roadmap_citation_is_isolation_error(tmp_path):
    root = _make_project(tmp_path)
    _use_doc(root).write_text("# architect\n\nOut of scope (ROADMAP O1).\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("cites ROADMAP O1" in m for m in _isolation_errors(verifier))


def test_dev_path_in_inline_code_is_isolation_error(tmp_path):
    root = _make_project(tmp_path)
    _use_doc(root).write_text("# architect\n\nWritten into `meta/reviews/x.md`.\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("path meta/reviews/x.md" in m for m in _isolation_errors(verifier))


def test_dev_path_after_a_code_fence_is_isolation_error(tmp_path):
    """C158: a fence's own backticks must not join the inline-code pairing.

    Paired over the whole file, a closed fence leaves a span boundary in the next prose line, so
    the dev-tree path in the inline code that follows the block is read as prose and passes the
    check unseen.
    """
    root = _make_project(tmp_path)
    _use_doc(root).write_text(
        "# architect\n\nThe gate runs:\n\n```bash\nakmon verify\n```\n\nIt reads `meta/reviews/x.md` first.\n",
        encoding="utf-8",
    )
    verifier = verify.Verifier(root)
    verifier.run()
    errors = _isolation_errors(verifier)
    assert any("path meta/reviews/x.md" in m for m in errors), errors
    assert not any("path bash" in m for m in errors), errors


def test_dev_path_in_markdown_link_is_isolation_error(tmp_path):
    root = _make_project(tmp_path)
    _use_doc(root).write_text("# architect\n\nSee [the record](../../decisions/0001-x.md).\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("decisions/0001-x.md" in m for m in _isolation_errors(verifier))


def test_bare_prose_dev_name_is_isolation_error(tmp_path):
    """An unambiguous dev-artifact name leaks even outside a path/link (no backticks)."""
    root = _make_project(tmp_path)
    _use_doc(root).write_text("# architect\n\nVerification runs self_ci before handoff.\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("names self_ci" in m for m in _isolation_errors(verifier))


def test_generic_dev_vocabulary_is_allowed(tmp_path):
    """The bare concept words stay legal — only number-pinned citations, dev paths, and
    unambiguous dev names leak. Generic words (sync/verify/pytest/design/decisions) do not."""
    root = _make_project(tmp_path)
    _use_doc(root).write_text(
        "# architect\n\nFile an ADR; detail lives in decisions/ ADRs and design/ docs.\n"
        "Run sync and verify, then pytest. Capture the project roadmap before building.\n",
        encoding="utf-8",
    )
    verifier = verify.Verifier(root)
    verifier.run()
    assert not _isolation_errors(verifier), _isolation_errors(verifier)


def test_live_tree_use_surface_isolation_passes():
    """Regression for C35: skills/stats-digest/SKILL.md cited docs/design/model-routing.md,
    a real leak on the live tree that the fixture-only tests above could not catch."""
    verifier = verify.Verifier(_AKMON_ROOT.parent.parent)
    verifier.check_use_surface_isolation()
    assert not _isolation_errors(verifier), _isolation_errors(verifier)


def test_examples_dir_is_deliberately_not_scanned_for_use_surface(tmp_path):
    """C35: examples/ bridges to the dev tree the same way README/CHANGELOG do (worked
    examples with provenance citations for a maintainer, not operative consumer guidance) —
    confirmed deliberate, not an accidental gap in _USE_OPERATIVE_GLOBS."""
    root = _make_project(tmp_path)
    akmon = root / "_aitna" / "akmon"
    examples_dir = akmon / "examples"
    examples_dir.mkdir()
    (examples_dir / "gate-anatomy.md").write_text(
        "# example\n\nSee [the audit](../meta/reviews/architecture-audit.md).\n",
        encoding="utf-8",
    )
    verifier = verify.Verifier(root)
    verifier.check_use_surface_isolation()
    assert not _isolation_errors(verifier), _isolation_errors(verifier)


# --------------------------------------------------------------------------------------
# errors
# --------------------------------------------------------------------------------------


def test_missing_agents_md_is_error(tmp_path):
    root = _make_project(tmp_path)
    (root / "AGENTS.md").unlink()
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("AGENTS.md is missing" in message for message in _messages(verifier.findings, "error"))


def test_missing_release_agent_definition_is_error(tmp_path):
    root = _make_project(tmp_path)
    (root / "_aitna" / "akmon" / "agents" / "release.md").unlink()
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("agents/release.md is missing" in message for message in _messages(verifier.findings, "error"))


def test_missing_changelog_is_error(tmp_path):
    root = _make_project(tmp_path)
    (root / "_aitna" / "akmon" / "CHANGELOG.md").unlink()
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("CHANGELOG.md is missing" in message for message in _messages(verifier.findings, "error"))


def test_agents_md_missing_anchor_is_error(tmp_path):
    root = _make_project(tmp_path)
    (root / "AGENTS.md").write_text("# AGENTS\nno anchors here\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("akmon block is missing" in message for message in _messages(verifier.findings, "error"))


def test_agents_md_generated_marker_is_error(tmp_path):
    root = _make_project(tmp_path)
    (root / "AGENTS.md").write_text(
        AGENTS_MD + f"\n<!-- {sync.generated_marker()} -->\n",
        encoding="utf-8",
    )
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("hand-reviewed source" in message for message in _messages(verifier.findings, "error"))


def test_claude_pointer_must_import_agents_md(tmp_path):
    root = _make_project(tmp_path)
    (root / "CLAUDE.md").write_text(
        "# CLAUDE.md\n\nSee [AGENTS.md](AGENTS.md).\n",
        encoding="utf-8",
    )
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("must import @AGENTS.md" in message for message in _messages(verifier.findings, "error"))


def test_vendor_pointer_without_agents_link_is_error(tmp_path):
    root = _make_project(tmp_path)
    (root / ".github" / "copilot-instructions.md").write_text(
        "# Copilot Instructions\n\nNo canonical pointer here.\n",
        encoding="utf-8",
    )
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("do not point at AGENTS.md" in message for message in _messages(verifier.findings, "error"))


def test_missing_vendor_pointers_do_not_emit_a_pointer_ok(tmp_path):
    root = tmp_path
    (root / "AGENTS.md").write_text(AGENTS_MD, encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.check_cross_agent_contract()
    assert not any(
        finding.code == "pointers.vendor-agents-link" and finding.severity == "ok" for finding in verifier.findings
    )


def test_a_path_with_a_line_separator_is_escaped_before_it_reaches_a_finding(tmp_path):
    root = tmp_path
    agent = root / "_aitna" / "agents" / "bad\nERROR forged.rule victim"
    agent.mkdir(parents=True)
    verifier = verify.Verifier(root)
    verifier.check_agent_charters()
    assert len(verifier.findings) == 1
    finding = verifier.findings[0]
    assert finding.severity == "error"
    assert r"\nERROR forged.rule victim" in finding.target
    assert len(render(finding).splitlines()) == 1


def test_the_legacy_role_dir_warning_stays_visible_and_never_fails_strict(tmp_path, capsys):
    root = _make_project(tmp_path)
    _write(root / "_aitna" / "agents" / "engineer" / "README.md", "See `_aitna/akmon/roles/engineer.md`.\n")
    assert verify.main(["--project-root", str(root)]) == 0
    capsys.readouterr()
    assert verify.main(["--project-root", str(root), "--strict", "--quiet"]) == 0
    assert capsys.readouterr().out.count("WARN charters.legacy-role-dir _aitna/agents/engineer:") == 1
    # the exemption is only for that code: another warning still fails strict
    (root / ".gitignore").write_text("nothing useful\n", encoding="utf-8")
    assert verify.main(["--project-root", str(root), "--strict", "--quiet"]) == 1


def test_a_learn_charter_directory_warns_and_never_fails_strict(tmp_path, capsys):
    root = _make_project(tmp_path)
    _write(root / "_aitna" / "agents" / "learn" / "README.md", "See `_aitna/akmon/roles/learn.md`.\n")
    assert verify.main(["--project-root", str(root), "--strict", "--quiet"]) == 0
    assert capsys.readouterr().out.count("WARN charters.legacy-role-dir _aitna/agents/learn:") == 1


def test_a_charter_linking_an_agent_definition_passes_the_role_link_check(tmp_path):
    _write(tmp_path / "_aitna" / "agents" / "release" / "README.md", "Read `_aitna/akmon/agents/release.md`.\n")
    verifier = verify.Verifier(tmp_path)
    verifier.check_agent_charters()
    assert [(finding.severity, finding.code) for finding in verifier.findings] == [("ok", "charters.role-link")]


def test_a_charter_linking_a_missing_role_or_agent_definition_warns_per_target(tmp_path):
    root = _make_project(tmp_path)
    _write(
        root / "_aitna" / "agents" / "development" / "README.md",
        "Roles `_aitna/akmon/roles/review.md`, `_aitna/akmon/roles/nope.md` and `_aitna/akmon/roles/nope.md` again;"
        " agent [x](../akmon/agents/ghost.md).\n",
    )
    verifier = verify.Verifier(root)
    verifier.check_agent_charters()
    missing = [finding for finding in verifier.findings if finding.code == "charters.role-link-target"]
    assert [(finding.severity, finding.target) for finding in missing] == [
        ("warn", "_aitna/agents/development/README.md")
    ] * 2
    assert "_aitna/akmon/roles/nope.md, which is not in the standard tree" in missing[0].message
    assert "_aitna/akmon/agents/ghost.md" in missing[1].message
    assert "role definition that exists under _aitna/akmon/roles/" in missing[0].fix
    assert [finding.code for finding in verifier.findings if finding.severity == "ok"] == ["charters.role-link"]


def test_a_missing_link_target_fails_strict_unlike_the_legacy_warning(tmp_path, capsys):
    root = _make_project(tmp_path)
    _write(root / "_aitna" / "agents" / "development" / "README.md", "See `_aitna/akmon/roles/nope.md`.\n")
    assert verify.main(["--project-root", str(root)]) == 0
    capsys.readouterr()
    assert verify.main(["--project-root", str(root), "--strict", "--quiet"]) == 1
    assert "WARN charters.role-link-target" in capsys.readouterr().out


def test_link_targets_are_not_resolved_for_a_legacy_role_directory(tmp_path):
    root = _make_project(tmp_path)
    _write(root / "_aitna" / "agents" / "learn" / "README.md", "See `_aitna/akmon/roles/learn.md`.\n")
    verifier = verify.Verifier(root)
    verifier.check_agent_charters()
    assert not [finding for finding in verifier.findings if finding.code == "charters.role-link-target"]


def test_link_targets_resolve_against_the_embedded_tree_in_package_mode(tmp_path):
    root = tmp_path / "pkg"
    _write(root / "_aitna" / ".akmon.toml", 'mount = "package"\n')
    _write(
        root / "_aitna" / "agents" / "development" / "README.md",
        "See `_aitna/akmon/roles/architect.md` and `_aitna/akmon/roles/nonexistent.md`.\n",
    )
    verifier = verify.Verifier(root)
    verifier.check_agent_charters()
    missing = [finding for finding in verifier.findings if finding.code == "charters.role-link-target"]
    assert len(missing) == 1
    assert "nonexistent.md" in missing[0].message


def test_a_release_charter_directory_is_the_current_layout_not_legacy(tmp_path):
    _write(tmp_path / "_aitna" / "agents" / "release" / "README.md", "Read `_aitna/akmon/agents/release.md`.\n")
    verifier = verify.Verifier(tmp_path)
    verifier.check_agent_charters()
    assert not [finding for finding in verifier.findings if finding.code == "charters.legacy-role-dir"]


def test_a_role_named_charter_directory_still_verifies_with_the_legacy_warning(tmp_path):
    agents = tmp_path / "_aitna" / "agents"
    _write(agents / "development" / "README.md", "See `_aitna/akmon/roles/review.md`.\n")
    _write(agents / "engineer" / "README.md", "See `_aitna/akmon/roles/engineer.md`.\n")
    _write(agents / "release" / "README.md", "See `_aitna/akmon/agents/release.md`.\n")
    _write(agents / "learn" / "README.md", "See `_aitna/akmon/agents/learning.md`.\n")
    _write(agents / "learning" / "README.md", "See `_aitna/akmon/agents/learning.md`.\n")
    verifier = verify.Verifier(tmp_path)
    verifier.check_agent_charters()
    legacy = [finding for finding in verifier.findings if finding.code == "charters.legacy-role-dir"]
    assert [(finding.severity, finding.target) for finding in legacy] == [
        ("warn", "_aitna/agents/engineer"),
        ("warn", "_aitna/agents/learn"),
    ]
    assert "ADR 0027/D04" in legacy[0].fix
    assert "_aitna/agents/development/README.md" in legacy[0].fix
    assert "_aitna/agents/learning/README.md" in legacy[1].fix  # a learn/ directory moves to the learning agent
    # the role-named charter keeps passing its own checks: only the warning is added
    assert not [finding for finding in verifier.findings if finding.severity == "error"]
    assert [finding.target for finding in verifier.findings if finding.code == "charters.role-link"] == [
        "_aitna/agents/development/README.md",
        "_aitna/agents/engineer/README.md",
        "_aitna/agents/learn/README.md",
        "_aitna/agents/learning/README.md",
        "_aitna/agents/release/README.md",
    ]


def test_skills_without_agents_source_root_reference_is_warning(tmp_path):
    root = _make_project(tmp_path)
    agents_without_skills = AGENTS_MD.replace(
        "Skills live in `_aitna/skills/` and root `skills/`; generated vendor skill stubs are pointers only.\n",
        "",
    )
    (root / "AGENTS.md").write_text(agents_without_skills, encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("does not mention source skill roots" in message for message in _messages(verifier.findings, "warn"))


def test_skill_missing_frontmatter_is_error(tmp_path):
    root = _make_project(tmp_path)
    (root / "_aitna" / "akmon" / "skills" / "demo" / "SKILL.md").write_text("# demo\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("missing required frontmatter" in message for message in _messages(verifier.findings, "error"))


def test_skill_missing_required_frontmatter_field_is_error(tmp_path):
    root = _make_project(tmp_path)
    (root / "_aitna" / "akmon" / "skills" / "demo" / "SKILL.md").write_text(
        SKILL_MD.replace("owner: akmon\n", ""),
        encoding="utf-8",
    )
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("frontmatter is missing: metadata.owner" in message for message in _messages(verifier.findings, "error"))


def _skill_codes(root: Path, text: str, name: str = "demo") -> set[str]:
    skill = root / "_aitna" / "akmon" / "skills" / name / "SKILL.md"
    skill.parent.mkdir(parents=True, exist_ok=True)
    skill.write_text(text, encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    return {
        finding.code
        for finding in verifier.findings
        if finding.code.startswith("skills.") and finding.severity == "error"
    }


def test_skill_contract_accepts_the_fixture_without_when_to_use(tmp_path):
    assert "when_to_use" not in SKILL_MD
    assert _skill_codes(_make_project(tmp_path), SKILL_MD) == set()


def test_skill_owner_at_the_top_level_is_not_metadata_owner(tmp_path):
    root = _make_project(tmp_path)
    text = SKILL_MD.replace("metadata:\n  owner: akmon\n", "owner: akmon\n")
    assert _skill_codes(root, text) == {"skills.required-fields"}


@pytest.mark.parametrize("name", ["Demo", "-demo", "demo-", "de--mo", "de_mo", "a" * 65])
def test_skill_name_outside_the_standard_is_error(tmp_path, name):
    root = _make_project(tmp_path)
    assert "skills.name-format" in _skill_codes(root, SKILL_MD.replace("name: demo\n", f"name: {name}\n"), name)


def test_skill_name_of_64_characters_is_accepted(tmp_path):
    root = _make_project(tmp_path)
    name = "a" * 64
    assert _skill_codes(root, SKILL_MD.replace("name: demo\n", f"name: {name}\n"), name) == set()


@pytest.mark.parametrize(("length", "codes"), [(1024, set()), (1025, {"skills.description-length"})])
def test_skill_description_limit(tmp_path, length, codes):
    root = _make_project(tmp_path)
    text = SKILL_MD.replace(
        "description: Demonstrates the akmon skill contract. Use for verifier fixture coverage.\n",
        f"description: {'d' * length}\n",
    )
    assert _skill_codes(root, text) == codes


@pytest.mark.parametrize(
    ("description", "codes"),
    [
        ("Produces a report: counts per herd. Use when asked.", {"skills.frontmatter-yaml"}),
        ("Produces the okapi #1 digest. Use when asked.", {"skills.frontmatter-yaml"}),
        ("#1 digest of okapis. Use when asked.", {"skills.frontmatter-yaml"}),
        ('"Produces a report: counts, the #1 digest. Use when asked."', set()),
        ("'Produces a report: counts, the #1 digest. Use when asked.'", set()),
        ("Produces a C# report. Use when asked.", set()),
    ],
)
def test_skill_frontmatter_yaml_hazards(tmp_path, description, codes):
    root = _make_project(tmp_path)
    text = SKILL_MD.replace(
        "description: Demonstrates the akmon skill contract. Use for verifier fixture coverage.\n",
        f"description: {description}\n",
    )
    assert _skill_codes(root, text) == codes


def test_skill_frontmatter_yaml_hazard_in_a_nested_value(tmp_path):
    root = _make_project(tmp_path)
    text = SKILL_MD.replace("  owner: akmon\n", "  owner: team: akmon\n")
    assert _skill_codes(root, text) == {"skills.frontmatter-yaml"}


def test_agents_md_should_not_link_generated_agents_skill_stubs(tmp_path):
    root = _make_project(tmp_path)
    (root / "AGENTS.md").write_text(AGENTS_MD + "\nUse `.agents/skills/demo/SKILL.md`.\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any(".agents/skills stubs" in message for message in _messages(verifier.findings, "warn"))


def test_obsolete_generated_agents_skill_stub_is_error(tmp_path):
    root = _make_project(tmp_path)
    stale = root / ".agents" / "skills" / "old-skill" / "SKILL.md"
    stale.parent.mkdir(parents=True)
    stale.write_text(f"---\n# {sync.generated_marker()}\nname: old-skill\n---\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any(".agents/skills/old-skill/SKILL.md" in message for message in _messages(verifier.findings, "error"))


def test_skill_frontmatter_name_must_match_directory(tmp_path):
    root = _make_project(tmp_path)
    (root / "_aitna" / "akmon" / "skills" / "demo" / "SKILL.md").write_text(
        SKILL_MD.replace("name: demo\n", "name: other\n"),
        encoding="utf-8",
    )
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("name must match its skill directory" in message for message in _messages(verifier.findings, "error"))


def test_agents_md_should_not_link_generated_skill_stubs(tmp_path):
    root = _make_project(tmp_path)
    (root / "AGENTS.md").write_text(
        AGENTS_MD + "\nUse `.claude/skills/demo/SKILL.md`.\n",
        encoding="utf-8",
    )
    verifier = verify.Verifier(root)
    verifier.run()
    assert any(
        "generated .claude/skills or .agents/skills stubs" in message
        for message in _messages(verifier.findings, "warn")
    )


def test_stale_generated_pointer_is_error(tmp_path):
    root = _make_project(tmp_path)
    (root / "CLAUDE.md").write_text("hand-edited, drifted\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("generated pointers are stale" in message for message in _messages(verifier.findings, "error"))


def test_obsolete_generated_skill_stub_is_error(tmp_path):
    root = _make_project(tmp_path)
    stale = root / ".claude" / "skills" / "old-skill" / "SKILL.md"
    stale.parent.mkdir(parents=True)
    stale.write_text(f"# old-skill\n\n<!-- {sync.generated_marker()} -->\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("old-skill/SKILL.md" in message for message in _messages(verifier.findings, "error"))


def test_missing_memory_index_is_error(tmp_path):
    root = _make_project(tmp_path)
    (root / "_aitna" / "memory" / "README.md").unlink()
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("needs README.md index" in message for message in _messages(verifier.findings, "error"))


def test_main_returns_1_on_error(tmp_path):
    root = _make_project(tmp_path)
    (root / "AGENTS.md").unlink()
    assert verify.main(["--project-root", str(root)]) == 1


# --------------------------------------------------------------------------------------
# warnings
# --------------------------------------------------------------------------------------


def test_legacy_memory_index_is_warning(tmp_path):
    root = _make_project(tmp_path)
    memory = root / "_aitna" / "memory"
    (memory / "README.md").unlink()
    _write(memory / "MEMORY.md", "# Memory\n- note.md\n")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("README.md is the preferred index" in message for message in _messages(verifier.findings, "warn"))


def test_memory_file_missing_from_index_is_warning(tmp_path):
    root = _make_project(tmp_path)
    _write(root / "_aitna" / "memory" / "orphan.md", "unlisted\n")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("not mentioned in index" in message for message in _messages(verifier.findings, "warn"))


def test_gitignore_without_env_pattern_is_warning(tmp_path):
    root = _make_project(tmp_path)
    (root / ".gitignore").write_text("__pycache__/\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("*.env" in message for message in _messages(verifier.findings, "warn"))


# --------------------------------------------------------------------------------------
# the dotted layer (ADR 0028 D01): the legacy local/ folder, and .local/ .ergon/ not ignored
# --------------------------------------------------------------------------------------


def _local_layer(findings, code):
    return [finding for finding in findings if finding.code == code]


@pytest.mark.parametrize(
    ("text", "covered"),
    [
        ("", False),
        ("_aitna/.local/\n", True),
        ("/_aitna/.local/\n", True),
        ("_aitna/.local\n", True),
        (".local/\n", True),
        ("_aitna/\n", True),
        ("# _aitna/.local/\n", False),
        ("_aitna/local/\n", False),
        ("_aitna/.local/\n!_aitna/.local/\n", False),
        ("!_aitna/.local/\n_aitna/.local/\n", True),
        ("  _aitna/.local/  \n", True),
    ],
)
def test_gitignore_covers_a_literal_line_naming_the_path_or_a_parent(text, covered):
    assert verify._gitignore_covers(text, "_aitna/.local") is covered


def test_gitignore_covers_a_pointer_declared_dev_root(tmp_path):
    assert verify._gitignore_covers("/tools/ai/.ergon/\n", "tools/ai/.ergon") is True
    assert verify._gitignore_covers("/_aitna/.ergon/\n", "tools/ai/.ergon") is False
    assert verify._gitignore_covers(".ergon/\n", "tools/ai/.ergon") is True


def test_a_project_without_the_local_layer_folders_raises_no_finding_about_them(tmp_path):
    root = _make_project(tmp_path)
    verifier = verify.Verifier(root)
    verifier.run()
    assert _local_layer(verifier.findings, "layout.local-legacy") == []
    assert _local_layer(verifier.findings, "gitignore.local-layer") == []


def test_a_legacy_local_folder_is_one_warning_naming_the_move_and_nothing_is_moved(tmp_path):
    root = _make_project(tmp_path)
    _write(root / "_aitna" / "local" / "handoff" / "C1-x" / "HANDOFF.md")
    verifier = verify.Verifier(root)
    verifier.run()
    (finding,) = _local_layer(verifier.findings, "layout.local-legacy")
    assert finding.severity == "warn"
    assert finding.target == "_aitna/local"
    assert "_aitna/local/ to _aitna/.local/" in finding.message
    assert "_aitna/local/handoff/ and _aitna/local/plans/ into _aitna/.ergon/<id>-<name>/" in finding.message
    assert "never moves it silently" in finding.message
    assert (root / "_aitna" / "local" / "handoff" / "C1-x" / "HANDOFF.md").is_file()
    assert not (root / "_aitna" / ".local").exists()


def test_a_legacy_local_folder_follows_a_declared_dev_root(tmp_path):
    root = _make_project(tmp_path)
    _write(root / ".aitna-root", "tools/ai\n")
    _write(root / "tools" / "ai" / "local" / "TASKS.md")
    verifier = verify.Verifier(root)
    verifier.run()
    assert [f.target for f in _local_layer(verifier.findings, "layout.local-legacy")] == ["tools/ai/local"]


@pytest.mark.parametrize("name", [".local", ".ergon"])
def test_an_unignored_dotted_folder_is_a_warning_naming_the_folder(tmp_path, name):
    root = _make_project(tmp_path)
    (root / "_aitna" / name).mkdir()
    verifier = verify.Verifier(root)
    verifier.run()
    (finding,) = _local_layer(verifier.findings, "gitignore.local-layer")
    assert finding.severity == "warn"
    assert finding.target == ".gitignore"
    assert f"_aitna/{name}/ exists but .gitignore does not ignore it" in finding.message
    assert f"Add _aitna/{name}/ to .gitignore" in finding.fix


def test_an_ignored_dotted_folder_raises_no_warning(tmp_path):
    root = _make_project(tmp_path)
    (root / "_aitna" / ".local").mkdir()
    (root / "_aitna" / ".ergon").mkdir()
    (root / ".gitignore").write_text(GITIGNORE + "_aitna/.local/\n_aitna/.ergon/\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert _local_layer(verifier.findings, "gitignore.local-layer") == []


def test_a_dotted_folder_without_any_gitignore_is_unignored(tmp_path):
    root = _make_project(tmp_path)
    (root / ".gitignore").unlink()
    (root / "_aitna" / ".ergon").mkdir()
    verifier = verify.Verifier(root)
    verifier.run()
    assert len(_local_layer(verifier.findings, "gitignore.local-layer")) == 1


def test_a_linked_worktree_names_the_main_checkouts_ergon_folder_by_its_full_path(tmp_path):
    """The ergons of a linked worktree live in the main checkout, outside its root: the check names that folder
    and leaves its ignore list to the main checkout, instead of failing on a path it cannot make relative."""
    import subprocess

    main = tmp_path / "main"
    main.mkdir()
    git = ["git", "-C", str(main), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
    (main / "AGENTS.md").write_text("main\n", encoding="utf-8")  # what marks the main checkout as a project
    subprocess.run([*git, "add", "AGENTS.md"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "init"], check=True)
    linked = tmp_path / "linked"
    subprocess.run([*git, "worktree", "add", "-q", "-b", "side", str(linked)], check=True)
    root = _make_project(linked)
    (main / "_aitna" / ".ergon").mkdir(parents=True)
    verifier = verify.Verifier(root)
    verifier.run()  # does not raise
    assert _local_layer(verifier.findings, "gitignore.local-layer") == []


def test_the_local_layer_warnings_fail_only_under_strict(tmp_path, capsys):
    root = _make_project(tmp_path)
    (root / "_aitna" / "local").mkdir()
    assert verify.main(["--project-root", str(root)]) == 0
    assert verify.main(["--project-root", str(root), "--strict"]) == 1
    assert "WARN layout.local-legacy _aitna/local:" in capsys.readouterr().out


def test_ci_missing_akmon_commands_is_warning(tmp_path):
    root = _make_project(tmp_path)
    (root / ".github" / "workflows" / "ci.yml").write_text("name: CI\non: [push]\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("CI should run" in message for message in _messages(verifier.findings, "warn"))


def _tasks(root: Path) -> Path:
    return root / "_aitna" / "TASKS.md"


def test_well_formed_index_tasks_is_ok(tmp_path):
    root = _make_project(tmp_path)
    _tasks(root).write_text(
        "# TASKS\n\n- T1 · do a thing · active · engineer · ship the thing\n",
        encoding="utf-8",
    )
    verifier = verify.Verifier(root)
    verifier.run()
    assert "warn" not in _levels(verifier.findings), _messages(verifier.findings, "warn")


def test_missing_akmon_gitignore_is_warning(tmp_path):
    root = _make_project(tmp_path)
    (root / "_aitna" / "akmon" / ".gitignore").unlink()
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("_aitna/akmon/.gitignore is missing" in message for message in _messages(verifier.findings, "warn"))


def test_akmon_gitignore_without_pycache_is_warning(tmp_path):
    root = _make_project(tmp_path)
    (root / "_aitna" / "akmon" / ".gitignore").write_text("*.env\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("should ignore __pycache__/" in message for message in _messages(verifier.findings, "warn"))


def test_done_entry_in_active_tasks_is_warning(tmp_path):
    root = _make_project(tmp_path)
    _tasks(root).write_text("- T1 · old work · done · engineer · finished\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("TASKS_ARCHIVE.md" in message for message in _messages(verifier.findings, "warn"))


def test_entry_without_status_is_warning(tmp_path):
    root = _make_project(tmp_path)
    _tasks(root).write_text("- T1 · vague · engineer · no status token here\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    warnings = _messages(verifier.findings, "warn")
    assert any("status outside" in message and "T1" in message for message in warnings), warnings


def test_free_form_status_is_warning_even_when_the_prose_says_blocked(tmp_path):
    """The defect the old whole-line search could not see: the status field is what is checked."""
    root = _make_project(tmp_path)
    _tasks(root).write_text(
        "- T1 · a thing · code-complete & D2-pending (D2-1) · engineer · nothing here is blocked\n",
        encoding="utf-8",
    )
    verifier = verify.Verifier(root)
    verifier.run()
    warnings = _messages(verifier.findings, "warn")
    assert any("status outside" in message and "T1" in message for message in warnings), warnings


def test_prose_containing_done_is_not_reported_as_a_done_entry(tmp_path):
    """The mirror defect: `done` anywhere in the line used to mean the entry was finished."""
    root = _make_project(tmp_path)
    _tasks(root).write_text(
        "- T1 · a thing · active · engineer · the previous attempt is done with; this one is not\n",
        encoding="utf-8",
    )
    verifier = verify.Verifier(root)
    verifier.run()
    assert not any("TASKS_ARCHIVE.md" in message for message in _messages(verifier.findings, "warn"))


def test_status_qualifier_and_emphasis_stay_valid(tmp_path):
    root = _make_project(tmp_path)
    _tasks(root).write_text(
        "- T1 · a thing · blocked (after T9) · engineer · waits on T9\n"
        "- T2 · another · **deferred** · engineer · parked on purpose\n",
        encoding="utf-8",
    )
    verifier = verify.Verifier(root)
    verifier.run()
    assert "warn" not in _levels(verifier.findings), _messages(verifier.findings, "warn")


def test_indented_note_under_an_entry_is_not_an_entry(tmp_path):
    """A note under an entry is not held to the entry grammar (pipelines/tasks.md)."""
    root = _make_project(tmp_path)
    _tasks(root).write_text(
        "- T1 · a thing · active · engineer · ship it\n"
        "    - **finding A · the sub-bullet that used to be read as an entry**\n",
        encoding="utf-8",
    )
    verifier = verify.Verifier(root)
    verifier.run()
    assert "warn" not in _levels(verifier.findings), _messages(verifier.findings, "warn")


def test_done_entry_is_named_in_the_archive_warning(tmp_path):
    root = _make_project(tmp_path)
    _tasks(root).write_text(
        "- T1 · old work · done · engineer · finished\n- T2 · live work · active · engineer · ongoing\n",
        encoding="utf-8",
    )
    verifier = verify.Verifier(root)
    verifier.run()
    warnings = [message for message in _messages(verifier.findings, "warn") if "TASKS_ARCHIVE.md" in message]
    assert warnings and "T1" in warnings[0] and "T2" not in warnings[0], warnings


def test_dates_in_tasks_are_warning(tmp_path):
    root = _make_project(tmp_path)
    _tasks(root).write_text("- T1 · do a thing · active · engineer · landed 2026-06-21\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("dates" in message for message in _messages(verifier.findings, "warn"))


def test_oversized_tasks_file_is_warning(tmp_path):
    root = _make_project(tmp_path)
    _tasks(root).write_text("\n".join(f"line {i}" for i in range(250)), encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("index" in message for message in _messages(verifier.findings, "warn"))


def test_strict_turns_warning_into_failure(tmp_path):
    root = _make_project(tmp_path)
    (root / ".gitignore").write_text("nothing useful\n", encoding="utf-8")
    assert verify.main(["--project-root", str(root)]) == 0  # warning only → ok without strict
    assert verify.main(["--project-root", str(root), "--strict"]) == 1  # strict → fail


# --------------------------------------------------------------------------------------
# changelog (ADR 0001 §9)
# --------------------------------------------------------------------------------------


def _changelog(root: Path) -> Path:
    return root / "_aitna" / "akmon" / "CHANGELOG.md"


def test_changelog_with_unreleased_is_ok(tmp_path):
    root = _make_project(tmp_path)
    _changelog(root).write_text("# Changelog\n\n## Unreleased\n\n### Added\n- x\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert not any("CHANGELOG" in message for message in _messages(verifier.findings, "warn"))
    assert any("Unreleased section" in message for message in _messages(verifier.findings, "ok"))


def test_changelog_without_unreleased_is_warning(tmp_path):
    root = _make_project(tmp_path)
    _changelog(root).write_text("# Changelog\n\n## v0.1.0\n\n### Added\n- x\n", encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.run()
    assert any("Unreleased" in message for message in _messages(verifier.findings, "warn"))


# --------------------------------------------------------------------------------------
# a vendored mount's leftovers (ADR 0009, C118 amendment)
# --------------------------------------------------------------------------------------


def _leftovers(root: Path, mount: str) -> list:
    _write(root / "_aitna" / ".akmon.toml", f'mount = "{mount}"\n')
    _write(root / "_aitna" / "akmon" / "meta" / "TASKS.md")  # what a pre-C118 vendored copy kept
    _write(root / "_aitna" / "akmon" / ".gitignore", "__pycache__/\n")  # init writes it
    verifier = verify.Verifier(root)
    verifier.check_vendored_leftovers()
    return verifier.findings


def test_a_vendored_mount_warns_about_each_entry_the_carrier_does_not_ship(tmp_path):
    root = _make_project(tmp_path)
    _write(root / "_aitna" / "akmon" / "OLD.md")
    findings = _leftovers(root, "vendored")
    assert [(f.severity, f.code, f.target) for f in findings] == [
        ("warn", "layout.vendored-leftover", "_aitna/akmon/OLD.md"),
        ("warn", "layout.vendored-leftover", "_aitna/akmon/meta"),
    ]
    assert findings[1].message == (
        "_aitna/akmon/meta is no longer shipped by the akmon carrier; `akmon init --mode vendored` copies only "
        "the standard's members and leaves it in place"
    )
    assert findings[1].fix == "Remove _aitna/akmon/meta by hand if the mount should match the carrier."
    assert (root / "_aitna" / "akmon" / "meta" / "TASKS.md").is_file()  # verify deletes nothing


@pytest.mark.parametrize("mount", ["submodule", "subtree", "package"])
def test_only_a_vendored_mount_is_a_copy_with_leftovers(tmp_path, mount):
    # submodule and subtree are the git tree and keep meta/ on purpose; package mounts nothing
    assert _leftovers(_make_project(tmp_path), mount) == []


# --------------------------------------------------------------------------------------
# akmon's ruff.toml in a Node project with no Python (C129)
# --------------------------------------------------------------------------------------

_INIT_RUFF_TOML = (
    "# ruff with akmon's Python rules; adjust them here with extend-select, extend-ignore and\n"
    '# per-file-ignores.\nextend = "_aitna/{mount}/profiles/ruff.toml"\n'
)


def _ruff_findings(root: Path, ruff_toml: str | None, *manifests: str) -> list:
    for name in manifests:
        _write(root / name, "{}\n" if name == "package.json" else "")
    if ruff_toml is not None:
        _write(root / "ruff.toml", ruff_toml)
    verifier = verify.Verifier(root)
    verifier.check_ruff_without_python()
    return verifier.findings


@pytest.mark.parametrize("mount", ["akmon", ".akmon"])
def test_inits_ruff_toml_in_a_node_project_without_python_warns(tmp_path, mount):
    [finding] = _ruff_findings(tmp_path, _INIT_RUFF_TOML.format(mount=mount), "package.json")
    assert (finding.severity, finding.code, finding.target) == ("warn", "check.ruff-without-python", "ruff.toml")
    assert finding.message == (
        "ruff.toml is the one akmon init writes for ruff, but this project has package.json and no Python "
        "files (pyproject.toml, setup.py, setup.cfg, requirements*.txt, Pipfile, uv.lock, poetry.lock, or a "
        "*.py file outside <dev root> and node_modules (git-tracked in a work tree)): ruff has nothing to lint here"
    )
    assert finding.fix == "Remove ruff.toml, and name the project's own checks under [check] in _aitna/.akmon.toml."
    assert (tmp_path / "ruff.toml").is_file()  # verify deletes nothing


@pytest.mark.parametrize(
    ("ruff_toml", "manifests"),
    [
        pytest.param(None, ("package.json",), id="no-ruff-toml"),
        pytest.param(_INIT_RUFF_TOML.format(mount="akmon"), (), id="no-package-json"),
        pytest.param(_INIT_RUFF_TOML.format(mount="akmon"), ("package.json", "pyproject.toml"), id="pyproject"),
        pytest.param(_INIT_RUFF_TOML.format(mount="akmon"), ("package.json", "setup.py"), id="setup-py"),
        pytest.param(_INIT_RUFF_TOML.format(mount="akmon"), ("package.json", "setup.cfg"), id="setup-cfg"),
        pytest.param(_INIT_RUFF_TOML.format(mount="akmon"), ("package.json", "requirements.txt"), id="requirements"),
        pytest.param(_INIT_RUFF_TOML.format(mount="akmon"), ("package.json", "Pipfile"), id="pipfile"),
        pytest.param(_INIT_RUFF_TOML.format(mount="akmon"), ("package.json", "app/x.py"), id="python-source"),
        pytest.param(_INIT_RUFF_TOML.format(mount="akmon") + "line-length = 100\n", ("package.json",), id="edited"),
        pytest.param(_INIT_RUFF_TOML.format(mount="akmon").replace("\n", "\r\n"), ("package.json",), id="crlf"),
        pytest.param(_INIT_RUFF_TOML.format(mount="other"), ("package.json",), id="other-path"),
    ],
)
def test_a_ruff_toml_akmon_did_not_write_or_a_python_project_is_never_named(tmp_path, ruff_toml, manifests):
    assert _ruff_findings(tmp_path, ruff_toml, *manifests) == []


def test_the_ruff_toml_verify_matches_is_the_one_init_writes(tmp_path):
    """One template (``bin/sync.json``) for both: init's output is what the check recognizes."""
    _write(tmp_path / "package.json", "{}\n")
    record = tmp_path / "_aitna" / ".akmon.toml"
    _write(record, 'mount = "submodule"\n')
    attach = _init._Attach(tmp_path, "_aitna", "submodule", previous=None)
    _init._setup_checks(attach, record, "akmon", ask=False, log=lambda message: None)
    [finding] = _ruff_findings(tmp_path, None)
    assert finding.code == "check.ruff-without-python"


# --------------------------------------------------------------------------------------
# a Python-ecosystem mount in a project with no Python (C129, ADR 0020 D02 amendment)
# --------------------------------------------------------------------------------------


def _mount_ecosystem_findings(root: Path, record: str | None, *manifests: str) -> list:
    for name in manifests:
        _write(root / name, "{}\n" if name == "package.json" else "")
    if record is not None:
        _write(root / "_aitna" / ".akmon.toml", record)
    verifier = verify.Verifier(root)
    verifier.check_python_mount_without_python()
    return verifier.findings


_MOUNT_SWITCH = "node _aitna/akmon/js/akmon/cli.mjs init --ecosystem node"


@pytest.mark.parametrize(
    ("record", "switch"),
    [
        pytest.param(None, _MOUNT_SWITCH, id="no-record"),
        pytest.param('mount = "submodule"\n', _MOUNT_SWITCH, id="no-ecosystem"),
        # a Python-vendored copy lacks the data the JavaScript CLI reads: npx at the newer of the
        # recorded and the installed release (`switch_tag`; the installed one is 0.5.0 here)
        pytest.param(
            'mount = "vendored"\necosystem = "python"\nakmon_version = "0.3.0"\n',
            "npx github:akumidv/ai_akmon#v0.5.0 init --ecosystem node",
            id="python-vendored-older-record",
        ),
        pytest.param(
            'mount = "vendored"\necosystem = "python"\nakmon_version = "0.6.0"\n',
            "npx github:akumidv/ai_akmon#v0.6.0 init --ecosystem node",
            id="python-vendored-newer-record",
        ),
        pytest.param(
            'mount = "vendored"\nakmon_version = "0.6.0.dev0"\n',
            "npx github:akumidv/ai_akmon#main init --ecosystem node",
            id="vendored-development",
        ),
        pytest.param('mount = "subtree"\necosystem = ""\n', _MOUNT_SWITCH, id="empty"),
    ],
)
def test_a_python_mount_in_a_project_with_only_package_json_warns_with_the_switch(
    tmp_path, monkeypatch, record, switch
):
    monkeypatch.setattr(verify.sync_tool, "_installed_akmon_version", lambda: "0.5.0")
    root = _make_project(tmp_path)
    [finding] = _mount_ecosystem_findings(root, record, "package.json")
    assert (finding.severity, finding.code, finding.target) == ("warn", "attach.mount-ecosystem", "_aitna/.akmon.toml")
    assert finding.message == (
        "the mount at _aitna/akmon runs on the Python implementation "
        '(_aitna/.akmon.toml does not say ecosystem = "node"), '
        "but this project has package.json and no Python files (pyproject.toml, setup.py, setup.cfg, "
        "requirements*.txt, Pipfile, uv.lock, poetry.lock, or a *.py file outside <dev root> and "
        "node_modules (git-tracked in a work tree)): every machine "
        "that runs its hooks and checks needs Python"
    )
    assert finding.fix == f"Switch the mount to the JavaScript implementation with `{switch}`."


@pytest.mark.parametrize(
    ("record", "manifests"),
    [
        pytest.param('mount = "submodule"\n', (), id="no-package-json"),
        pytest.param('mount = "submodule"\n', ("package.json", "pyproject.toml"), id="pyproject"),
        pytest.param('mount = "submodule"\n', ("package.json", "setup.py"), id="setup-py"),
        pytest.param('mount = "submodule"\n', ("package.json", "setup.cfg"), id="setup-cfg"),
        pytest.param('mount = "submodule"\n', ("package.json", "requirements.txt"), id="requirements"),
        pytest.param('mount = "submodule"\n', ("package.json", "uv.lock"), id="uv-lock"),
        pytest.param('mount = "submodule"\n', ("package.json", "poetry.lock"), id="poetry-lock"),
        pytest.param('mount = "submodule"\n', ("package.json", "app/x.py"), id="python-source"),
        pytest.param('mount = "package"\n', ("package.json",), id="package-mode"),
    ],
)
def test_a_python_project_or_package_mode_is_never_named_for_the_mount_ecosystem(tmp_path, record, manifests):
    assert _mount_ecosystem_findings(_make_project(tmp_path), record, *manifests) == []


def test_main_refuses_a_mounted_node_record(tmp_path, capsys):
    """A mounted record naming ``ecosystem = "node"`` is the JavaScript implementation's (C129): this
    verify refuses it, exit 2, before any check, as it refuses a Node package record."""
    root = _make_project(tmp_path)
    _write(root / "_aitna" / ".akmon.toml", 'mount = "submodule"\necosystem = "node"\n')
    assert verify.main(["--project-root", str(root)]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert 'names ecosystem = "node"' in captured.err
    # the command it names is the mount's own CLI, not the package's npx (C129 step 8)
    assert captured.err.endswith(
        "run the JavaScript implementation for it: node _aitna/akmon/js/akmon/cli.mjs verify\n"
    )


def test_a_missing_mount_is_not_named_for_the_mount_ecosystem(tmp_path):
    _write(tmp_path / "AGENTS.md", AGENTS_MD)
    assert _mount_ecosystem_findings(tmp_path, 'mount = "submodule"\n', "package.json") == []


def test_the_vendored_members_verify_reads_are_inits(tmp_path):
    """verify runs from the mount, where ``src/akmon/init.json`` is not: its copy is pinned equal."""
    init_data = json.loads((_AKMON_ROOT / "src" / "akmon" / "init.json").read_text(encoding="utf-8"))
    assert _VERIFY_DATA["vendored_tree_members"] == init_data["tree_members"]
    # a Node copy's extra members, by the top-level name the check sees (C129)
    assert _VERIFY_DATA["vendored_node_members"] == [member.split("/")[0] for member in init_data["tree_members_node"]]


# --------------------------------------------------------------------------------------
# integration record (_aitna/.akmon.toml) — a consumer artifact, non-gating when absent
# --------------------------------------------------------------------------------------

_VALID_ATTACH = 'akmon_version = "v0.3.0"\nattached_archetype = "package/python"\nlast_realign = "v0.3.0"\n'


def _attach(root: Path) -> Path:
    return root / "_aitna" / ".akmon.toml"


def test_attach_record_missing_is_non_gating(tmp_path):
    root = _make_project(tmp_path)  # _make_project never writes .akmon.toml
    verifier = verify.Verifier(root)
    verifier.check_attach_record()
    assert "warn" not in _levels(verifier.findings)
    assert "error" not in _levels(verifier.findings)
    assert any(".akmon.toml not present" in m for m in _messages(verifier.findings, "ok"))


def test_attach_record_valid_is_ok(tmp_path):
    root = _make_project(tmp_path)
    _attach(root).write_text(_VALID_ATTACH, encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.check_attach_record()
    assert any("records akmon version v0.3.0" in m for m in _messages(verifier.findings, "ok"))


def test_attach_record_is_not_asked_of_the_standard_running_itself(tmp_path, monkeypatch):
    """A49: akmon's own record declares its gates, not the attach keys, so a missing key is no error."""
    root = _make_project(tmp_path)
    shutil.rmtree(root / "_aitna" / "akmon")
    _attach(root).write_text('[test]\nrunner = "uv run pytest"\n', encoding="utf-8")
    monkeypatch.setattr(sync, "_TREE_ROOT", root.resolve())
    verifier = verify.Verifier(root)
    verifier.check_attach_record()
    assert verifier.findings == []


def test_attach_record_still_gates_a_consumer_whose_tree_is_elsewhere(tmp_path):
    root = _make_project(tmp_path)
    _attach(root).write_text('[test]\nrunner = "uv run pytest"\n', encoding="utf-8")
    verifier = verify.Verifier(root)
    verifier.check_attach_record()
    assert "error" in _levels(verifier.findings)


def _record(root: Path, *, pin: str, realigned: str) -> None:
    _attach(root).write_text(
        f'akmon_version = "{pin}"\nattached_archetype = "package/python"\nlast_realign = "{realigned}"\n',
        encoding="utf-8",
    )


def test_attach_realign_matching_the_pin_is_ok(tmp_path):
    root = _make_project(tmp_path)
    _record(root, pin="v0.3.0", realigned="v0.3.0")
    verifier = verify.Verifier(root)
    verifier.check_attach_record()
    assert "error" not in _levels(verifier.findings)
    assert any("realigned at v0.3.0" in m for m in _messages(verifier.findings, "ok"))


def test_attach_realign_behind_the_pin_is_error(tmp_path):
    """The state a package-mode bump leaves when `sync` ran and `init` did not."""
    root = _make_project(tmp_path)
    _record(root, pin="0.4.0.dev0", realigned="v0.2.1")
    verifier = verify.Verifier(root)
    verifier.check_attach_record()
    errors = _messages(verifier.findings, "error")
    assert any("0.4.0.dev0" in m and "v0.2.1" in m for m in errors)
    assert any(finding.code == "attach.realign" and "akmon init" in finding.fix for finding in verifier.findings)


def test_attach_realign_accepts_the_two_recorded_spellings(tmp_path):
    """A mounted record writes `git describe` and a package one writes PEP 440 — same version."""
    root = _make_project(tmp_path)
    _record(root, pin="0.3.0", realigned="v0.3.0")
    verifier = verify.Verifier(root)
    verifier.check_attach_record()
    assert "error" not in _levels(verifier.findings)


def test_attach_realign_ignores_a_describe_distance(tmp_path):
    """A mount past its tag is `cli._skew_notice`'s fact, not a missing realign."""
    root = _make_project(tmp_path)
    _record(root, pin="v0.3.0-5-gabc1234", realigned="v0.3.0")
    verifier = verify.Verifier(root)
    verifier.check_attach_record()
    assert "error" not in _levels(verifier.findings)


def test_attach_realign_silent_when_the_record_is_malformed(tmp_path):
    """One finding per defect: a record missing keys cannot also be judged for freshness."""
    root = _make_project(tmp_path)
    _write(_attach(root), 'akmon_version = "v0.3.0"\n')
    verifier = verify.Verifier(root)
    verifier.check_attach_record()
    assert not any(finding.code == "attach.realign" for finding in verifier.findings)


def test_attach_record_malformed_is_error(tmp_path):
    root = _make_project(tmp_path)
    _attach(root).write_text('akmon_version = "v0.3.0"\n', encoding="utf-8")  # missing the other keys
    verifier = verify.Verifier(root)
    verifier.check_attach_record()
    errors = _messages(verifier.findings, "error")
    assert any("missing required key" in m for m in errors)


@pytest.mark.parametrize(
    ("version_key", "toml_value"),
    [
        ("akmon_version", "42"),
        ("last_realign", '{ version = "v0.3.0" }'),
    ],
)
def test_attach_record_rejects_non_string_versions(tmp_path, version_key, toml_value):
    root = _make_project(tmp_path)
    values = {
        "akmon_version": '"v0.3.0"',
        "attached_archetype": '"package/python"',
        "last_realign": '"v0.3.0"',
    }
    values[version_key] = toml_value
    _attach(root).write_text(
        "".join(f"{key} = {value}\n" for key, value in values.items()),
        encoding="utf-8",
    )

    verifier = verify.Verifier(root)
    verifier.check_attach_record()

    errors = [finding for finding in verifier.findings if finding.severity == "error"]
    assert len(errors) == 1
    assert errors[0].code == "attach.record"
    assert version_key in errors[0].message
    assert "expected non-empty strings" in errors[0].message
    assert not any(finding.code == "attach.realign" for finding in verifier.findings)


def test_attach_record_skipped_without_akmon_submodule(tmp_path):
    # No _aitna/akmon/ mounted (e.g. verify run against the akmon repo itself): skip entirely.
    root = tmp_path
    _write(root / "_aitna" / "TASKS.md")
    verifier = verify.Verifier(root)
    verifier.check_attach_record()
    assert verifier.findings == []


def test_attach_record_fires_for_package_mode_without_mount_dir(tmp_path):
    # No mount at all, but .akmon.toml exists (the only trace a package-mode consumer
    # leaves) — the gate must fire, not skip (ADR 0009 §4).
    root = tmp_path
    _write(_attach(root), 'akmon_version = "v0.3.0"\n')  # missing attached_archetype/last_realign
    verifier = verify.Verifier(root)
    verifier.check_attach_record()
    assert any("missing required key" in m for m in _messages(verifier.findings, "error"))


def test_attach_record_valid_for_package_mode_without_mount_dir(tmp_path):
    root = tmp_path
    _write(_attach(root), 'mount = "package"\n' + _VALID_ATTACH)
    verifier = verify.Verifier(root)
    verifier.check_attach_record()
    assert "error" not in _levels(verifier.findings)
    assert any("records akmon version v0.3.0" in m for m in _messages(verifier.findings, "ok"))


@pytest.mark.parametrize(
    ("manifest", "level", "text"),
    [
        ('[dependency-groups]\ndev = [\n  "pytest",\n  "akmon==0.4.0",\n]\n', "ok", "pins akmon in a dev group"),
        ('[dependency-groups]\ndev = [\n  "akmon==0.4.0",\n', "warn", "not valid TOML"),
    ],
    ids=["multi-line-dev-pin", "unreadable"],
)
def test_package_pin_check_reads_the_manifest_it_gates_on(tmp_path, manifest, level, text):
    root = tmp_path
    _write(_attach(root), 'mount = "package"\n' + _VALID_ATTACH)
    _write(root / "pyproject.toml", manifest)
    verifier = verify.Verifier(root)
    verifier.check_package_pin()
    assert any(text in m for m in _messages(verifier.findings, level)), verifier.findings


# --------------------------------------------------------------------------------------
# mount mode "package" (ADR 0009 §4, C37 slice B): a synthetic package-mode project that
# goes end-to-end green after a real sync run, plus the individual re-pointed/re-rooted/
# skipped checks. Mounted-mode fixtures/tests above are untouched and must still pass
# unchanged — that is the byte-identical regression guard for existing consumers.
# --------------------------------------------------------------------------------------

PACKAGE_AGENTS_MD = """# AGENTS.md

## Dev layer — akmon

Read `akmon path` to find the standard tree locally (roles, MODEL.md). Archetype:
`ARCHETYPES.md`. Read `_aitna/memory` at session start.

@_aitna/.akmon/guardrails/_common.md

The owner verifies consequential decisions recorded in ADRs. D5 is always-on. Secrets come from `.env`.
Delegation is the default.
Skills live in `_aitna/skills/` and root `skills/`; generated vendor skill stubs are pointers only.
"""

PACKAGE_CI_YML = """name: CI
on: [push]
jobs:
  checks:
    runs-on: ubuntu-latest
    steps:
      - run: uv run akmon sync --check
      - run: uv run akmon verify --strict
"""


def _package_akmon_toml() -> str:
    """A package-mode record of a project that *is* realigned to what is installed.

    Both version keys carry the installed version, because these fixtures run a real ``sync``,
    and ``sync`` restamps ``akmon_version`` with it (``sync._package_mode_akmon_toml``). A
    literal here would make every whole-verifier package-mode test assert the one state
    ``attach.realign`` exists to reject — an unrealigned project — instead of the green path.
    """
    version = sync._installed_akmon_version() or "0.3.0.dev0"
    return (
        f'mount = "package"\nakmon_version = "{version}"\nattached_archetype = "package"\nlast_realign = "{version}"\n'
    )


def _make_package_mode_project(tmp_path: Path) -> Path:
    """A minimal package-mode project: no mounted tree at all. ``standard_tree_root``
    resolves to this checkout's own akmon tree (the dev-bench "embedded tree" fallback —
    the same property slice A's/B's sync.py tests already rely on), so the standard-tree
    content checks (basic layout, USE-surface isolation, model-routing, skills) validate
    against real, already-compliant content with no extra fixture setup needed.
    """
    root = tmp_path
    _write(root / "AGENTS.md", PACKAGE_AGENTS_MD)
    _write(root / "_aitna" / "TASKS.md")
    _write(root / "_aitna" / ".akmon.toml", _package_akmon_toml())

    _write(root / "_aitna" / "agents" / "development" / "README.md", "See `_aitna/akmon/roles/engineer.md`.\n")
    _write(root / "_aitna" / "memory" / "note.md", "fact\n")
    _write(root / "_aitna" / "memory" / "README.md", "# Memory\n- note.md\n")

    _write(root / ".gitignore", GITIGNORE)
    _write(root / ".github" / "workflows" / "ci.yml", PACKAGE_CI_YML)
    # The console script the generated wiring names. A real consumer has it by construction —
    # the dev-group pin puts it in the project venv on install — and since C77 the hook
    # commands reference it, so a fixture without it is not a package-mode project.
    launcher = root / ".venv" / "bin" / "akmon"
    _write(launcher, "#!/bin/sh\n")
    launcher.chmod(0o755)

    # a real sync run: materializes the imported .akmon/guardrails and writes the vendor
    # pointers, exactly as attaching for real would.
    files, errors = sync._planned_files(root)
    assert errors == []
    result = sync._apply(files, write=True, root=root)
    assert not result.errors
    return root


def test_package_mode_project_verifies_green_after_real_sync(tmp_path):
    root = _make_package_mode_project(tmp_path)
    verifier = verify.Verifier(root)
    verifier.run()
    assert "error" not in _levels(verifier.findings), _messages(verifier.findings, "error")
    assert "warn" not in _levels(verifier.findings), _messages(verifier.findings, "warn")


def test_main_strict_passes_on_package_mode_project(tmp_path):
    root = _make_package_mode_project(tmp_path)
    assert verify.main(["--project-root", str(root), "--strict"]) == 0


def test_check_hooks_checks_the_wheels_scripts_in_package_mode(tmp_path):
    """It used to short-circuit here, on the grounds that the generated-pointers check already
    covered the materialized copies. There are no copies since C77: the wiring calls
    ``akmon hook``, so these files' existence in the tree *is* what it rests on."""
    root = tmp_path
    _write(root / "_aitna" / ".akmon.toml", 'mount = "package"\n')
    verifier = verify.Verifier(root)
    verifier.check_hooks()
    assert _levels(verifier.findings) == {"ok"}
    assert any("hooks/codex-hook.py" in finding.message for finding in verifier.findings)


def test_check_hook_launcher_passes_when_the_project_venv_has_the_script(tmp_path):
    root = tmp_path
    _write(root / "_aitna" / ".akmon.toml", 'mount = "package"\n')
    launcher = root / ".venv" / "bin" / "akmon"
    _write(launcher, "#!/bin/sh\n")
    launcher.chmod(0o755)
    verifier = verify.Verifier(root)
    verifier.check_hook_launcher()
    assert _levels(verifier.findings) == {"ok"}


def test_check_hook_launcher_errors_and_names_the_silence(tmp_path):
    """The finding has to say *how* it fails: a hook command whose executable is missing
    produces no session-visible error at all, so "the guardrails are off" is not deducible
    from anything the developer would otherwise see."""
    root = tmp_path
    _write(root / "_aitna" / ".akmon.toml", 'mount = "package"\n')
    verifier = verify.Verifier(root)
    verifier.check_hook_launcher()
    assert _levels(verifier.findings) == {"error"}
    message = verifier.findings[0].message
    assert ".venv/bin/akmon" in message
    assert "silently" in message


def test_check_hook_launcher_errors_when_the_script_is_not_executable(tmp_path):
    root = tmp_path
    _write(root / "_aitna" / ".akmon.toml", 'mount = "package"\n')
    launcher = root / ".venv" / "bin" / "akmon"
    _write(launcher, "#!/bin/sh\n")
    launcher.chmod(0o644)

    verifier = verify.Verifier(root)
    verifier.check_hook_launcher()

    assert _levels(verifier.findings) == {"error"}
    assert "not executable" in verifier.findings[0].message


# --------------------------------------------------------------------------------------
# C70 — codex host-trust (D2-27, design §7). conftest.py hides the real `codex` from PATH for
# every test; these carriers inject a hooks/list runner (and let `which` resolve codex), or,
# for the one end-to-end read-only carrier, put a stand-in `codex` executable first on PATH.
# Every fixture is the real generator's population for its root, never a hand-kept copy.
# --------------------------------------------------------------------------------------

_CANARY = "VENDOR_CANARY_7f3a"
_ABSENT = object()


def _write_codex_wiring(root: Path, text: str | None = None) -> None:
    """The real generator's `.codex/hooks.json` for ``root`` — or ``text`` in its place."""
    _write(root / ".codex" / "hooks.json", sync._codex_hooks_text(root) if text is None else text)


def _hook_entry(*, event: str, matcher: str, command: str, enabled=True, trust="trusted") -> dict:
    return {
        "handlerType": "command",
        "eventName": event,
        "matcher": matcher,
        "command": command,
        "enabled": enabled,
        "trustStatus": trust,
    }


def _generated_entries(root: Path) -> list[dict]:
    """One live, trusted hooks/list entry per entry the real generator wires for ``root``."""
    return [
        _hook_entry(event=event, matcher=matcher, command=command)
        for event, matcher, command in expected_codex_hooks(sync._codex_hooks(root))
    ]


def _hooks_list_runner(entries, calls=None):
    def runner(command, cwd, timeout):
        if calls is not None:
            calls.append((cwd, timeout))
        data = [{"cwd": str(cwd), "hooks": entries, "warnings": [], "errors": []}]
        return json.dumps({"id": 2, "result": {"data": data}})

    return runner


def _live_query_verifier(root: Path, monkeypatch, runner) -> verify.Verifier:
    """A Verifier on which `codex` resolves and whose hooks/list answer is ``runner``'s."""
    real_which = shutil.which
    monkeypatch.setattr(
        verify.shutil,
        "which",
        lambda name, *args, **kwargs: "/usr/bin/codex" if name == "codex" else real_which(name, *args, **kwargs),
    )
    return verify.Verifier(root, codex_hooks_runner=runner)


def _host_trust(verifier: verify.Verifier) -> list:
    return [finding for finding in verifier.findings if finding.code == "codex.host-trust"]


def _only_host_trust_message(verifier: verify.Verifier) -> str:
    (finding,) = _host_trust(verifier)
    return finding.message


# Wiring the gate has to stop at *before* parsing: the first four would raise in the parse.
_UNUSABLE_WIRING = ["not-json", "not-an-object", "hooks-not-an-object", "unknown-event", "stale", "reformatted"]


def _unusable_wiring(root: Path, kind: str) -> str:
    wiring = sync._codex_hooks(root)
    if kind == "stale":
        wiring["hooks"]["PreToolUse"][0]["hooks"].pop()
        return json.dumps(wiring, indent=2) + "\n"
    if kind == "reformatted":  # the same object, not the same text — stale to `sync --check`
        return json.dumps(wiring)
    return {
        "not-json": "{not json",
        "not-an-object": "[]",
        "hooks-not-an-object": json.dumps({"hooks": []}),
        "unknown-event": json.dumps({"hooks": {"UnknownEvent": [{"hooks": [{"type": "command", "command": "x"}]}]}}),
    }[kind]


def test_the_generated_population_is_seven_command_entries(tmp_path):
    """The carriers below derive their fixture from the real generator; pin its size so a
    shrinking population cannot quietly thin the corpus."""
    assert len(_generated_entries(tmp_path)) == 7


def test_check_codex_host_trust_is_silent_without_generated_wiring(tmp_path, monkeypatch):
    calls = []
    verifier = _live_query_verifier(tmp_path, monkeypatch, _hooks_list_runner([], calls))
    verifier.check_codex_host_trust()
    assert verifier.findings == []
    assert calls == []


@pytest.mark.parametrize("kind", _UNUSABLE_WIRING)
def test_check_codex_host_trust_neither_parses_nor_queries_unusable_wiring(tmp_path, monkeypatch, kind):
    """TASKS.md C70: "no call after missing/invalid/stale wiring" — and no traceback from
    parsing it first (third C70 review: `[]` and an unknown event raised)."""
    _write_codex_wiring(tmp_path, _unusable_wiring(tmp_path, kind))
    calls = []
    verifier = _live_query_verifier(tmp_path, monkeypatch, _hooks_list_runner(_generated_entries(tmp_path), calls))
    verifier.check_codex_host_trust()
    assert verifier.findings == []
    assert calls == []


@pytest.mark.parametrize("kind", _UNUSABLE_WIRING)
def test_run_reports_unusable_wiring_once_and_never_queries(tmp_path, monkeypatch, kind):
    """Through `run()`: the drift is exactly the one `pointers.generated-freshness` error, the
    host is never asked, and C70 adds nothing of its own."""
    root = _make_project(tmp_path)
    _write_codex_wiring(root, _unusable_wiring(root, kind))
    calls = []
    verifier = _live_query_verifier(root, monkeypatch, _hooks_list_runner(_generated_entries(root), calls))
    verifier.run()
    assert calls == []
    assert _host_trust(verifier) == []
    freshness = [f for f in verifier.findings if f.code == "pointers.generated-freshness"]
    assert [f.severity for f in freshness] == ["error"]
    assert ".codex/hooks.json" in freshness[0].message


def test_check_codex_host_trust_is_silent_when_the_generator_wires_nothing(tmp_path, monkeypatch):
    text = json.dumps({"hooks": {}}, indent=2) + "\n"
    monkeypatch.setattr(verify.sync_tool, "_codex_hooks_text", lambda root, data=None: text)
    _write_codex_wiring(tmp_path, text)
    calls = []
    verifier = _live_query_verifier(tmp_path, monkeypatch, _hooks_list_runner([], calls))
    verifier.check_codex_host_trust()
    assert verifier.findings == []
    assert calls == []


def test_check_codex_host_trust_skips_neutrally_when_codex_is_not_installed(tmp_path):
    """No `which` patch: conftest's codex-free PATH is the absent installation, the same
    mechanism self-CI's fixture legs use in place of a switch in verify."""
    _write_codex_wiring(tmp_path)
    calls = []
    verifier = verify.Verifier(tmp_path, codex_hooks_runner=_hooks_list_runner([], calls))
    verifier.check_codex_host_trust()
    assert _levels(verifier.findings) == {"ok"}
    assert "not installed" in verifier.findings[0].message
    assert calls == []


def test_check_codex_host_trust_ok_when_every_generated_entry_is_trusted(tmp_path, monkeypatch):
    _write_codex_wiring(tmp_path)
    verifier = _live_query_verifier(tmp_path, monkeypatch, _hooks_list_runner(_generated_entries(tmp_path)))
    verifier.check_codex_host_trust()
    assert _levels(verifier.findings) == {"ok"}


def test_check_codex_host_trust_ignores_extras_other_roots_and_order(tmp_path, monkeypatch):
    _write_codex_wiring(tmp_path)
    entries = [
        *reversed(_generated_entries(tmp_path)),
        _hook_entry(event="preToolUse", matcher="Bash", command="owner-hook", trust="untrusted"),
    ]

    def runner(command, cwd, timeout):
        data = [
            {"cwd": "/elsewhere", "hooks": [], "warnings": [], "errors": ["not this project"]},
            {"cwd": str(cwd), "hooks": entries, "warnings": [], "errors": []},
        ]
        return json.dumps({"id": 2, "result": {"data": data}})

    verifier = _live_query_verifier(tmp_path, monkeypatch, runner)
    verifier.check_codex_host_trust()
    assert _levels(verifier.findings) == {"ok"}


def test_check_codex_host_trust_zero_discovered_entries_is_every_one_missing(tmp_path, monkeypatch):
    _write_codex_wiring(tmp_path)
    verifier = _live_query_verifier(tmp_path, monkeypatch, _hooks_list_runner([]))
    verifier.check_codex_host_trust()
    assert _levels(verifier.findings) == {"warn"}
    assert _only_host_trust_message(verifier) == "Codex hook delivery is incomplete: missing (7)"


@pytest.mark.parametrize("index", range(7))
def test_check_codex_host_trust_warns_when_any_one_generated_entry_is_missing(tmp_path, monkeypatch, index):
    _write_codex_wiring(tmp_path)
    entries = _generated_entries(tmp_path)
    del entries[index]
    verifier = _live_query_verifier(tmp_path, monkeypatch, _hooks_list_runner(entries))
    verifier.check_codex_host_trust()
    assert _levels(verifier.findings) == {"warn"}
    assert _only_host_trust_message(verifier) == "Codex hook delivery is incomplete: missing (1)"
    assert exit_code(verifier.findings, strict=True) == 1


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"enabled": False}, "disabled"),
        ({"trustStatus": "untrusted"}, "untrusted"),
        ({"trustStatus": "modified"}, "modified"),
    ],
)
@pytest.mark.parametrize("index", range(3))
def test_check_codex_host_trust_names_each_inert_state_of_each_entry(tmp_path, monkeypatch, index, change, problem):
    _write_codex_wiring(tmp_path)
    entries = _generated_entries(tmp_path)
    entries[index] = {**entries[index], **change}
    verifier = _live_query_verifier(tmp_path, monkeypatch, _hooks_list_runner(entries))
    verifier.check_codex_host_trust()
    assert _levels(verifier.findings) == {"warn"}
    assert _only_host_trust_message(verifier) == f"Codex hook delivery is incomplete: {problem} (1)"


def test_check_codex_host_trust_aggregates_mixed_problems_into_one_warning(tmp_path, monkeypatch):
    _write_codex_wiring(tmp_path)
    entries = _generated_entries(tmp_path)
    entries[0] = {**entries[0], "trustStatus": "untrusted"}
    entries[1] = {**entries[1], "enabled": False}
    del entries[2]
    verifier = _live_query_verifier(tmp_path, monkeypatch, _hooks_list_runner(entries))
    verifier.check_codex_host_trust()
    assert _levels(verifier.findings) == {"warn"}
    assert _only_host_trust_message(verifier) == (
        "Codex hook delivery is incomplete: disabled (1); missing (1); untrusted (1)"
    )
    # The message carries categories and counts only, so the remediation cannot point at a list.
    assert _host_trust(verifier)[0].fix == "Open `/hooks` in Codex and re-approve the affected generated entries."
    assert exit_code(verifier.findings, strict=True) == 1
    assert exit_code(verifier.findings, strict=False) == 0


@pytest.mark.parametrize(
    "change",
    [
        {"enabled": "false"},
        {"enabled": _ABSENT},
        {"trustStatus": 7},
        {"trustStatus": _CANARY},
        {"command": ["x"]},
        {"matcher": {"x": 1}},
        {"handlerType": _ABSENT},
    ],
    ids=[
        "enabled-string-false",
        "enabled-absent",
        "trust-int",
        "trust-unknown",
        "command-list",
        "matcher-object",
        "handler-absent",
    ],
)
def test_check_codex_host_trust_malformed_hook_metadata_is_a_warning_never_green(tmp_path, monkeypatch, change):
    """Third C70 review: `enabled: "false"` read as enabled and a scalar hook was skipped, so a
    broken answer came out ok. Any malformed field is an uninspectable answer: warn, strict 1."""
    _write_codex_wiring(tmp_path)
    entries = _generated_entries(tmp_path)
    entries[0] = {k: v for k, v in {**entries[0], **change}.items() if v is not _ABSENT}
    verifier = _live_query_verifier(tmp_path, monkeypatch, _hooks_list_runner(entries))
    verifier.check_codex_host_trust()
    assert _levels(verifier.findings) == {"warn"}
    assert "could not be inspected" in _only_host_trust_message(verifier)
    assert _CANARY not in repr(verifier.findings)


@pytest.mark.parametrize("extra", [1, _CANARY, None])
def test_check_codex_host_trust_a_scalar_hook_element_is_a_warning(tmp_path, monkeypatch, extra):
    _write_codex_wiring(tmp_path)
    verifier = _live_query_verifier(tmp_path, monkeypatch, _hooks_list_runner([*_generated_entries(tmp_path), extra]))
    verifier.check_codex_host_trust()
    assert _levels(verifier.findings) == {"warn"}
    assert _CANARY not in repr(verifier.findings)


def test_check_codex_host_trust_warns_when_the_protocol_cannot_be_trusted(tmp_path, monkeypatch):
    _write_codex_wiring(tmp_path)
    verifier = _live_query_verifier(tmp_path, monkeypatch, lambda command, cwd, timeout: "not json")
    verifier.check_codex_host_trust()
    assert _levels(verifier.findings) == {"warn"}
    assert "hooks/list" in verifier.findings[0].message
    assert exit_code(verifier.findings, strict=True) == 1


def test_run_queries_the_host_exactly_once_after_valid_wiring(tmp_path, monkeypatch):
    """Driven through `Verifier.run()` only, never the method directly: deleting C70's call from
    `run()`, or calling it twice, fails here — the one-call carrier TASKS.md C70 names. The one
    call asks about the consumer root with the pinned 5.0 s query timeout (D2-40 (6))."""
    root = _make_project(tmp_path)
    calls = []
    verifier = _live_query_verifier(root, monkeypatch, _hooks_list_runner(_generated_entries(root), calls))
    verifier.run()
    assert calls == [(root, 5.0)]
    assert [finding.severity for finding in _host_trust(verifier)] == ["ok"]


@pytest.mark.parametrize("order", ["trusted-first", "untrusted-first"])
def test_check_codex_host_trust_ambiguous_duplicate_entries_warn(tmp_path, monkeypatch, order):
    _write_codex_wiring(tmp_path)
    entries = _generated_entries(tmp_path)
    duplicate = {**entries[0], "trustStatus": "untrusted"}
    entries = [entries[0], duplicate, *entries[1:]] if order == "trusted-first" else [duplicate, *entries]
    verifier = _live_query_verifier(tmp_path, monkeypatch, _hooks_list_runner(entries))
    verifier.check_codex_host_trust()
    assert _levels(verifier.findings) == {"warn"}
    assert _only_host_trust_message(verifier) == "Codex hook delivery is incomplete: ambiguous (1)"


@pytest.mark.parametrize("order", ["trusted-first", "empty-first"])
def test_check_codex_host_trust_a_second_answer_for_the_project_is_uninspectable(tmp_path, monkeypatch, order):
    """Fourth C70 review: `[trusted, empty]` for the same cwd read green and the reverse read
    `missing (4)`. Either order is now the same uninspectable warning, strict exit 1."""
    _write_codex_wiring(tmp_path)

    def runner(command, cwd, timeout):
        trusted = {"cwd": str(cwd), "hooks": _generated_entries(tmp_path), "warnings": [], "errors": []}
        empty = {**trusted, "hooks": []}
        data = [trusted, empty] if order == "trusted-first" else [empty, trusted]
        return json.dumps({"id": 2, "result": {"data": data}})

    verifier = _live_query_verifier(tmp_path, monkeypatch, runner)
    verifier.check_codex_host_trust()
    assert _only_host_trust_message(verifier) == (
        "codex app-server hooks/list could not be inspected: hooks/list answered this project more than once"
    )
    assert exit_code(verifier.findings, strict=True) == 1


def test_check_codex_host_trust_runner_failure_becomes_a_warn_not_a_crash(tmp_path, monkeypatch):
    """A runner that raises an exception other than CodexProtocolError (a write/flush failure, an
    exec race) must still produce a Finding, never propagate past check_codex_host_trust."""
    _write_codex_wiring(tmp_path)

    def flaky_runner(command, cwd, timeout):
        raise BrokenPipeError("exec race")

    verifier = _live_query_verifier(tmp_path, monkeypatch, flaky_runner)
    verifier.check_codex_host_trust()  # must not raise
    assert _levels(verifier.findings) == {"warn"}


def _raising(exc):
    def runner(command, cwd, timeout):
        raise exc

    return runner


def _answering(message):
    return lambda command, cwd, timeout: message if isinstance(message, str) else json.dumps(message)


def _project_answer(**fields):
    def runner(command, cwd, timeout):
        entry = {"cwd": str(cwd), "hooks": [], "warnings": [], "errors": [], **fields}
        return json.dumps({"id": 2, "result": {"data": [entry]}})

    return runner


class _VendorTextProtocolError(CodexProtocolError):
    def __str__(self):
        return _CANARY


@pytest.mark.parametrize(
    "runner",
    [
        _raising(RuntimeError(_CANARY)),
        _raising(OSError(5, _CANARY)),
        _raising(CodexProtocolError(_CANARY)),
        _raising(_VendorTextProtocolError("timeout")),
        _answering(_CANARY),
        _answering(json.dumps(_CANARY)),
        _answering({"id": _CANARY, "result": {"data": []}}),
        _answering({"id": 2, "error": {"code": _CANARY, "message": _CANARY}}),
        _answering({"id": 2, "error": {"code": -32000, "message": _CANARY}}),
        _answering({"id": 2, "result": {"data": _CANARY}}),
        _project_answer(errors=[_CANARY]),
        _project_answer(warnings=_CANARY),
        _project_answer(hooks=[_CANARY]),
    ],
    ids=[
        "exception-text",
        "os-error-text",
        "protocol-error-text",
        "protocol-error-str",
        "raw-body",
        "json-string-body",
        "response-id",
        "error-code-and-message",
        "error-message",
        "data-value",
        "project-errors",
        "project-warnings",
        "hook-element",
    ],
)
def test_check_codex_host_trust_never_prints_a_value_from_the_host(tmp_path, monkeypatch, runner):
    """design §7's no-vendor-output-leak boundary, per place a host value could ride in: the
    finding is a warning built from fixed categories, and the canary appears nowhere in it."""
    _write_codex_wiring(tmp_path)
    verifier = _live_query_verifier(tmp_path, monkeypatch, runner)
    verifier.check_codex_host_trust()
    assert _levels(verifier.findings) == {"warn"}
    assert _CANARY not in repr(verifier.findings)


def test_check_codex_host_trust_an_unknown_trust_status_is_not_echoed_as_a_problem_name(tmp_path, monkeypatch):
    """hook_trust_problems names an unknown trustStatus `unrecognized` rather than by value; the
    query layer rejects it first, so either way the vendor's word never reaches the summary."""
    _write_codex_wiring(tmp_path)
    entries = _generated_entries(tmp_path)
    entries[2] = {**entries[2], "trustStatus": _CANARY}
    verifier = _live_query_verifier(tmp_path, monkeypatch, _hooks_list_runner(entries))
    verifier.check_codex_host_trust()
    assert _CANARY not in repr(verifier.findings)


def test_no_environment_variable_turns_the_check_off(tmp_path, monkeypatch):
    """The retired AKMON_SKIP_CODEX_HOST_TRUST (third C70 review, no contract allows a bypass):
    setting it must change nothing — the host is still asked and its answer still reported."""
    monkeypatch.setenv("AKMON_SKIP_CODEX_HOST_TRUST", "1")
    _write_codex_wiring(tmp_path)
    entries = _generated_entries(tmp_path)
    entries[0] = {**entries[0], "trustStatus": "untrusted"}
    calls = []
    verifier = _live_query_verifier(tmp_path, monkeypatch, _hooks_list_runner(entries, calls))
    verifier.check_codex_host_trust()
    assert len(calls) == 1
    assert _levels(verifier.findings) == {"warn"}


_FAKE_CODEX_BODY = """import json, os, sys
with open(os.environ["FAKE_CODEX_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps({"argv": sys.argv[1:]}) + "\\n")
    log.flush()
    for line in sys.stdin:
        message = json.loads(line)
        log.write(json.dumps({"method": message.get("method"), "id": message.get("id")}) + "\\n")
        log.flush()
        if message.get("method") == "initialize":
            reply = {"id": message["id"], "result": {}}
        elif message.get("method") == "hooks/list":
            with open(os.environ["FAKE_CODEX_HOOKS"], encoding="utf-8") as state:
                hooks = json.load(state)
            project = {"cwd": message["params"]["cwds"][0], "hooks": hooks, "warnings": [], "errors": []}
            reply = {"id": message["id"], "result": {"data": [project]}}
        else:
            continue
        sys.stdout.write(json.dumps(reply) + "\\n")
        sys.stdout.flush()
"""


def _tree_snapshot(*roots: Path) -> dict:
    return {path: path.read_bytes() for root in roots for path in root.rglob("*") if path.is_file()}


def _fake_codex_host(tmp_path: Path, monkeypatch) -> tuple[Path, Path, Path, Path]:
    """A consumer with generated wiring, an isolated host home, and a stand-in `codex` first on
    PATH that answers hooks/list from a state file it re-reads on every query — so a carrier can
    change the host's trust between runs. Returns ``(root, home, state, log)``; the state starts
    as every generated entry live and trusted."""
    root = tmp_path / "consumer"
    root.mkdir()
    _write_codex_wiring(root)
    home = tmp_path / "home"
    _write(home / ".codex" / "config.toml", '[projects."/somewhere"]\ntrust_level = "trusted"\n')
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake = fake_bin / "codex"
    fake.write_text(f"#!{sys.executable}\n{_FAKE_CODEX_BODY}", encoding="utf-8")
    fake.chmod(0o755)
    state = tmp_path / "hooks-list.json"
    state.write_text(json.dumps(_generated_entries(root)), encoding="utf-8")
    log = tmp_path / "codex.log"
    monkeypatch.setenv("PATH", f"{fake_bin}{os.pathsep}{os.environ['PATH']}")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CODEX_HOME", str(home / ".codex"))
    monkeypatch.setenv("FAKE_CODEX_LOG", str(log))
    monkeypatch.setenv("FAKE_CODEX_HOOKS", str(state))
    return root, home, state, log


def _codex_log(log: Path) -> list[dict]:
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def test_check_codex_host_trust_end_to_end_is_read_only(tmp_path, monkeypatch):
    """The whole route through the default runner and a real subprocess — a stand-in `codex`
    first on PATH: the only requests sent are the handshake and hooks/list, with the pinned
    JSON-RPC ids 1 and 2 (D2-40 (6)) — nothing that grants trust or writes config — and neither
    the consumer tree nor the host's Codex home changes."""
    root, home, _, log = _fake_codex_host(tmp_path, monkeypatch)
    before = _tree_snapshot(root, home)

    verifier = verify.Verifier(root)
    verifier.check_codex_host_trust()

    assert [finding.severity for finding in _host_trust(verifier)] == ["ok"]
    records = _codex_log(log)
    assert records[0] == {"argv": ["app-server"]}
    assert records[1:] == [{"method": "initialize", "id": 1}, {"method": "hooks/list", "id": 2}]
    assert _tree_snapshot(root, home) == before


@pytest.mark.parametrize("reuse", [False, True], ids=["fresh-verifier", "same-verifier"])
def test_check_codex_host_trust_reports_the_host_state_current_at_each_run(tmp_path, monkeypatch, reuse):
    """TASKS.md C70 "current-state freshness" (fourth C70 review: every other carrier answers from
    a fixed runner, so a cached result would pass). The host's trust flips green -> inert -> green
    -> inert between runs; each run must report the state current at that run, through the real
    runner and one fresh `codex` process per run, as a new Verifier or the same one run again —
    so neither a module-level nor a per-instance cached answer survives."""
    root, _, state, log = _fake_codex_host(tmp_path, monkeypatch)
    live = _generated_entries(root)
    inert = [{**live[0], "trustStatus": "untrusted"}, *live[1:]]
    shared = verify.Verifier(root)
    seen = []
    for hooks in (live, inert, live, inert):
        state.write_text(json.dumps(hooks), encoding="utf-8")
        verifier = shared if reuse else verify.Verifier(root)
        already = len(_host_trust(verifier))
        verifier.check_codex_host_trust()
        (finding,) = _host_trust(verifier)[already:]
        seen.append((finding.severity, finding.message))

    green = ("ok", "every generated Codex hook entry is discovered, enabled, and trusted")
    inert_warning = ("warn", "Codex hook delivery is incomplete: untrusted (1)")
    assert seen == [green, inert_warning, green, inert_warning]
    assert [record for record in _codex_log(log) if "argv" in record] == [{"argv": ["app-server"]}] * 4


def test_check_hook_launcher_is_a_package_mode_check_only(tmp_path):
    root = tmp_path
    (root / "_aitna" / "akmon").mkdir(parents=True)
    verifier = verify.Verifier(root)
    verifier.check_hook_launcher()
    assert verifier.findings == []


def test_check_hooks_still_checks_mounted_paths_when_not_package_mode(tmp_path):
    root = tmp_path
    (root / "_aitna" / "akmon" / "hooks").mkdir(parents=True)
    verifier = verify.Verifier(root)
    verifier.check_hooks()
    assert _levels(verifier.findings) == {"error"}  # hook scripts missing -> errors, not skipped


def test_check_changelog_skips_in_package_mode_with_note(tmp_path):
    root = tmp_path
    _write(root / "_aitna" / ".akmon.toml", 'mount = "package"\n')
    verifier = verify.Verifier(root)
    verifier.check_changelog()
    assert len(verifier.findings) == 1
    assert verifier.findings[0].severity == "ok"
    assert verifier.findings[0].message == "package mode: changelog discipline is owned by the akmon repository"
    assert "generated-pointers" not in verifier.findings[0].message


def test_check_ci_package_mode_accepts_cli_invocation(tmp_path):
    root = tmp_path
    _write(root / "_aitna" / ".akmon.toml", 'mount = "package"\n')
    _write(
        root / ".github" / "workflows" / "ci.yml",
        "steps:\n  - run: uv run akmon sync --check\n  - run: uv run akmon verify --strict\n",
    )
    verifier = verify.Verifier(root)
    verifier.check_ci()
    assert _levels(verifier.findings) == {"ok"}


def test_check_ci_package_mode_rejects_mounted_style_command(tmp_path):
    root = tmp_path
    _write(root / "_aitna" / ".akmon.toml", 'mount = "package"\n')
    _write(root / ".github" / "workflows" / "ci.yml", "steps:\n  - run: python3 _aitna/akmon/bin/sync.py --check\n")
    verifier = verify.Verifier(root)
    verifier.check_ci()
    assert _levels(verifier.findings) == {"warn"}


_UV_SOURCE = '[dependency-groups]\ndev = ["akmon"]\n[tool.uv.sources]\nakmon = {source}\n'
_OUTSIDE_SOURCE = _UV_SOURCE.format(source='{ path = "../../akmon", editable = true }')


def _ci_findings(root: Path, manifest: str, workflow: str = PACKAGE_CI_YML, *, mount: str = "package") -> list:
    """The ``check_ci`` findings of a project with this manifest and one workflow."""
    _write(root / "_aitna" / ".akmon.toml", f'mount = "{mount}"\n')
    _write(root / "pyproject.toml", manifest)
    _write(root / ".github" / "workflows" / "akmon.yml", workflow)
    verifier = verify.Verifier(root)
    verifier.check_ci()
    return verifier.findings


@pytest.mark.parametrize(
    "manifest",
    [
        _OUTSIDE_SOURCE,
        _UV_SOURCE.format(source='{ path = "/srv/akmon" }'),
        _UV_SOURCE.format(source='[{ path = "../akmon", marker = "sys_platform == \'linux\'" }]'),
        '[tool.poetry.group.dev.dependencies]\nakmon = { path = "../akmon", develop = true }\n',
    ],
    ids=["uv-relative", "uv-absolute", "uv-source-list", "poetry-group"],
)
def test_check_ci_warns_when_ci_takes_akmon_from_outside_the_repository(tmp_path, manifest):
    findings = _ci_findings(tmp_path, manifest)
    assert [(f.severity, f.code, f.target) for f in findings] == [
        ("warn", "ci.akmon-checks", ".github/workflows/akmon.yml")
    ]
    assert "outside this repository" in findings[0].message
    assert exit_code(findings, strict=True) == 1


@pytest.mark.parametrize(
    "manifest",
    [
        '[dependency-groups]\ndev = ["akmon==0.4.0"]\n',
        _UV_SOURCE.format(source='{ git = "https://github.com/akumidv/ai_akmon", branch = "main" }'),
        _UV_SOURCE.format(source='{ path = "vendor/akmon" }'),
        _OUTSIDE_SOURCE.replace("\nakmon = ", "\nother = "),
        "not toml",
    ],
    ids=["version", "git-branch", "path-inside", "another-package", "unreadable"],
)
def test_check_ci_accepts_a_source_a_checkout_can_reach(tmp_path, manifest):
    assert _levels(_ci_findings(tmp_path, manifest)) == {"ok"}


@pytest.mark.parametrize(
    "workflow",
    [
        PACKAGE_CI_YML.replace("uv run akmon", "uv run --no-sources-package akmon akmon"),
        PACKAGE_CI_YML.replace("jobs:", 'env:\n  UV_NO_SOURCES: "1"\njobs:'),
        PACKAGE_CI_YML.replace(
            "steps:", "steps:\n      - run: git clone https://github.com/akumidv/ai_akmon ../../akmon"
        ),
    ],
    ids=["no-sources-flag", "no-sources-env", "clone"],
)
def test_check_ci_accepts_a_workflow_that_gets_akmon_another_way(tmp_path, workflow):
    assert _levels(_ci_findings(tmp_path, _OUTSIDE_SOURCE, workflow)) == {"ok"}


def test_check_ci_does_not_take_a_comment_for_an_override(tmp_path):
    workflow = "# the pin of ai_akmon is local, see --no-sources\n" + PACKAGE_CI_YML
    assert _levels(_ci_findings(tmp_path, _OUTSIDE_SOURCE, workflow)) == {"warn"}


def test_check_ci_reads_no_source_for_a_mounted_record(tmp_path):
    workflow = (
        "steps:\n  - run: python3 _aitna/akmon/bin/sync.py --check\n"
        "  - run: python3 _aitna/akmon/bin/verify.py --strict\n"
    )
    assert _levels(_ci_findings(tmp_path, _OUTSIDE_SOURCE, workflow, mount="submodule")) == {"ok"}


def test_check_agents_md_package_mode_contract(tmp_path):
    root = tmp_path
    _write(root / "_aitna" / ".akmon.toml", 'mount = "package"\n')
    _write(
        root / "AGENTS.md",
        "## Dev layer — akmon\n\n"
        "@_aitna/.akmon/guardrails/_common.md\n\n"
        "Read `akmon path`. Archetype: ARCHETYPES.md. Memory: _aitna/memory.\n"
        "The owner verifies consequential ADR decisions. D5 always-on. Secrets from .env. Delegation is the default.\n",
    )
    verifier = verify.Verifier(root)
    verifier.check_agents_md()
    assert _levels(verifier.findings) == {"ok"}


def test_a_self_hosted_tree_is_asked_for_no_consumer_scaffold(tmp_path, monkeypatch):
    """C245: akmon has no akmon block and no agents/memory folder; a consumer still needs all three."""
    root = _make_project(tmp_path)
    shutil.rmtree(root / "_aitna" / "akmon")
    shutil.rmtree(root / "_aitna" / "agents")
    shutil.rmtree(root / "_aitna" / "memory")
    (root / "AGENTS.md").write_text("# AGENTS\n", encoding="utf-8")
    asked = {"_aitna/agents is missing", "_aitna/memory is missing"}

    def errors() -> list[str]:
        verifier = verify.Verifier(root)
        verifier.check_basic_layout()
        verifier.check_agents_md()
        return _messages(verifier.findings, "error")

    consumer = errors()
    assert asked <= set(consumer)
    assert any("akmon block is missing" in message for message in consumer)

    monkeypatch.setattr(sync, "_TREE_ROOT", root.resolve())
    own = errors()
    assert not asked & set(own)
    assert not any("akmon block is missing" in message for message in own)
    (root / "AGENTS.md").unlink()
    assert "AGENTS.md is missing" in errors()


def test_check_agents_md_requires_direct_delegation_rule(tmp_path):
    root = tmp_path
    _write(root / "_aitna" / ".akmon.toml", 'mount = "package"\n')
    _write(
        root / "AGENTS.md",
        "## Dev layer — akmon\n\n"
        "@_aitna/.akmon/guardrails/_common.md\n\n"
        "Read `akmon path`. Archetype: ARCHETYPES.md. Memory: _aitna/memory.\n"
        "The owner verifies consequential ADR decisions. D5 always-on. Secrets from .env.\n",
    )
    verifier = verify.Verifier(root)
    verifier.check_agents_md()
    assert _levels(verifier.findings) == {"error"}
    assert any("direct delegation-default rule" in message for message in _messages(verifier.findings, "error"))


def test_check_agents_md_package_mode_does_not_accept_mounted_snippets_alone(tmp_path):
    # A mounted-style AGENTS.md (no guardrails @-import, no "akmon path" mention) must still
    # fail the package-mode contract even though it satisfies the mounted one.
    root = tmp_path
    _write(root / "_aitna" / ".akmon.toml", 'mount = "package"\n')
    _write(
        root / "AGENTS.md",
        "## Dev layer — akmon\n\n"
        "Model: `_aitna/akmon/README.md`. Roles: `_aitna/akmon/roles/`.\n"
        "Archetype: ARCHETYPES.md. Memory: _aitna/memory.\n"
        "The owner verifies consequential ADR decisions. D5 always-on. Secrets from .env.\n",
    )
    verifier = verify.Verifier(root)
    verifier.check_agents_md()
    assert _levels(verifier.findings) == {"error"}


def test_mounted_mode_standard_root_matches_akmon_mount(tmp_path):
    # The invariant that keeps mounted-mode verify output byte-identical: re-rooting onto
    # standard_root must resolve to exactly the same directory the old hardcoded path used.
    root = _make_project(tmp_path)
    verifier = verify.Verifier(root)
    assert verifier.standard_root == sync.akmon_root(root)


def test_check_standard_path_message_matches_check_path_wording_in_mounted_mode(tmp_path):
    root = _make_project(tmp_path)
    verifier = verify.Verifier(root)
    verifier.findings.clear()
    verifier.check_standard_path("README.md")
    assert verifier.findings[-1].message == f"{verifier.akmon}/README.md exists"


def test_check_standard_path_falls_back_to_standard_tree_label_in_package_mode(tmp_path):
    root = _make_package_mode_project(tmp_path)
    verifier = verify.Verifier(root)
    verifier.findings.clear()
    verifier.check_standard_path("README.md")
    assert verifier.findings[-1].message.startswith("standard tree:")
    assert verifier.findings[-1].message.endswith("README.md exists")


# --------------------------------------------------------------------------------------
# the providers table, and the keys ADR 0024 retired from the project overlay. The overlay is
# deep-merged *over* the shipped registry, so a stale `diversity_ladder` or vendor
# `second_opinion` object never displaces the new ladder or table — it rides along beside them,
# and every presence check still passes. It therefore has to be caught at the file it is written in.
# --------------------------------------------------------------------------------------


def _second_opinion_findings(root: Path, severity: str = "error") -> list[str]:
    verifier = verify.Verifier(root)
    verifier.run()
    return [f.target for f in verifier.findings if f.severity == severity and f.code == "routing.second-opinion"]


def _edit_registry(root: Path, edit) -> None:
    path = root / "_aitna" / "akmon" / "tools" / "model_routing" / "registry.json"
    registry = json.loads(path.read_text(encoding="utf-8"))
    edit(registry)
    path.write_text(json.dumps(registry), encoding="utf-8")


def test_a_compliant_providers_table_reports_no_second_opinion_error(tmp_path):
    root = _make_project(tmp_path)
    assert _second_opinion_findings(root) == []
    assert _second_opinion_findings(root, "ok")


@pytest.mark.parametrize("missing", ["operation", "model_flag", "report_dir", "family"])
def test_a_provider_row_missing_a_required_key_is_one_error(tmp_path, missing):
    root = _make_project(tmp_path)
    _edit_registry(root, lambda registry: registry["providers"]["codex"].pop(missing))
    assert _second_opinion_findings(root) == ["tools/model_routing/registry.json#providers"]


def test_a_null_family_is_declared_not_missing(tmp_path):
    """A carrier that fronts several families states `family: null`; the key must exist, not hold a value."""
    root = _make_project(tmp_path)
    _edit_registry(root, lambda registry: registry["providers"]["codex"].update(family=None))
    assert _second_opinion_findings(root) == []


def test_a_ladder_entry_naming_no_provider_is_one_error(tmp_path):
    root = _make_project(tmp_path)
    _edit_registry(root, lambda registry: registry["second_opinion_policy"].update(ladder=["claude", "ghost:m"]))
    assert _second_opinion_findings(root) == ["tools/model_routing/registry.json#second_opinion_policy"]


def test_a_vendor_whose_carrier_names_no_provider_is_one_error(tmp_path):
    root = _make_project(tmp_path)
    _edit_registry(root, lambda registry: registry["openai"].update(carrier="ghost"))
    assert _second_opinion_findings(root) == ["tools/model_routing/registry.json#openai"]


def test_a_registry_without_a_providers_table_is_one_error(tmp_path):
    root = _make_project(tmp_path)
    _edit_registry(root, lambda registry: registry.pop("providers"))
    assert "tools/model_routing/registry.json#providers" in _second_opinion_findings(root)


@pytest.mark.parametrize(
    ("overlay", "target"),
    [
        (
            {"second_opinion_policy": {"diversity_ladder": ["other-vendor"]}},
            "_aitna/model-routing.json#second_opinion_policy",
        ),
        ({"anthropic": {"second_opinion": {"report_dir": ".local/so/"}}}, "_aitna/model-routing.json#anthropic"),
        ({"vendor_x": {"second_opinion": {"cli": "claude"}}}, "_aitna/model-routing.json#vendor_x"),
    ],
)
def test_a_stale_overlay_key_is_one_error_naming_the_overlay(tmp_path, overlay, target):
    root = _make_project(tmp_path)
    _write(root / "_aitna" / "model-routing.json", json.dumps(overlay))
    assert _second_opinion_findings(root) == [target]


def test_an_overlay_declaring_a_provider_and_a_ladder_stays_clean(tmp_path):
    root = _make_project(tmp_path)
    overlay = {
        "providers": {"myqwen": {"argv": ["qwen", "-m", "{model}"], "family": "qwen"}},
        "second_opinion_policy": {"ladder": ["myqwen", "claude"]},
    }
    _write(root / "_aitna" / "model-routing.json", json.dumps(overlay))
    assert _second_opinion_findings(root) == []


def _second_opinion_errors(root: Path) -> list[tuple[str, str]]:
    verifier = verify.Verifier(root)
    verifier.run()
    return [
        (f.target, f.message) for f in verifier.findings if f.severity == "error" and f.code == "routing.second-opinion"
    ]


def _write_overlay(root: Path, overlay: dict) -> None:
    _write(root / "_aitna" / "model-routing.json", json.dumps(overlay))


def test_an_overlay_ladder_id_outside_the_merged_providers_is_one_error_quoting_the_overlay(tmp_path):
    root = _make_project(tmp_path)
    _write_overlay(root, {"second_opinion_policy": {"ladder": ["claude", "ghost"]}})

    errors = _second_opinion_errors(root)

    assert [target for target, _ in errors] == ["_aitna/model-routing.json#second_opinion_policy"]
    assert "_aitna/model-routing.json" in errors[0][1] and "undeclared: ghost" in errors[0][1]


def test_an_overlay_ladder_over_providers_the_overlay_itself_declares_is_ok(tmp_path):
    root = _make_project(tmp_path)
    _write_overlay(
        root,
        {
            "providers": {"mine": {"argv": ["mine", "-m", "{model}"], "family": "qwen"}},
            "second_opinion_policy": {"ladder": ["mine:big", "claude"]},
        },
    )
    verifier = verify.Verifier(root)
    verifier.run()
    assert _second_opinion_errors(root) == []
    assert any(
        f.severity == "ok" and f.target == "_aitna/model-routing.json#second_opinion_policy" for f in verifier.findings
    )


@pytest.mark.parametrize(
    ("row", "fragment"),
    [
        ({"argv": ["mine"]}, "family"),
        ({"argv": ["mine"], "family": "mimo"}, "family 'mimo' is not in second_opinion_policy.families"),
        (
            {"argv": ["mine"], "family": None, "model_families": {"x/y": "mimo"}},
            "model_families.x/y 'mimo' is not in second_opinion_policy.families",
        ),
        ({"argv": "mine -m {model}", "family": "qwen"}, "argv must be a non-empty list of strings"),
        ({"argv": [], "family": "qwen"}, "argv must be a non-empty list of strings"),
        (
            {"argv": ["mine"], "family": "qwen", "models": ["big"]},
            "argv holds no {model} placeholder",
        ),
        ({"argv": ["mine"], "family": "qwen", "prompt": "pipe"}, "prompt must be one of: argv, stdin"),
        ({"argv": ["mine"], "family": "qwen", "repo": "maybe"}, "repo must be one of: worktree, none, unknown"),
        ({"family": "qwen"}, "carries no argv and akmon ships no command for it"),
        (
            {"argv": ["mine"], "family": "qwen", "models": ["big"], "aliases": True},
            "aliases: true needs a catalog (file and format)",
        ),
        (
            {"argv": ["mine"], "family": "qwen", "aliases": True, "catalog": {"file": "~/x.json", "format": "nope"}},
            "catalog must be an object with a string file and a format of: codex-models-cache",
        ),
        (
            {"argv": ["mine"], "family": "qwen", "aliases": True, "catalog": "~/x.json"},
            "catalog must be an object with a string file and a format of: codex-models-cache",
        ),
        ({"argv": ["mine"], "family": "qwen", "aliases": "yes"}, "aliases must be true, or the key left out"),
        (
            {"argv": ["mine", "{model}"], "family": "qwen", "models": ["default"]},
            "models must not list the reserved token 'default'",
        ),
    ],
)
def test_an_overlay_provider_row_that_cannot_run_is_one_error_naming_the_row(tmp_path, row, fragment):
    root = _make_project(tmp_path)
    _write_overlay(root, {"providers": {"mine": row}})

    errors = _second_opinion_errors(root)

    assert [target for target, _ in errors] == ["_aitna/model-routing.json#providers.mine"]
    assert fragment in errors[0][1]
    assert "_aitna/model-routing.json" in errors[0][1]


def test_a_ladder_pin_on_a_row_without_a_model_placeholder_is_an_error(tmp_path):
    root = _make_project(tmp_path)
    _write_overlay(
        root,
        {
            "providers": {"mine": {"argv": ["mine"], "family": "qwen"}},
            "second_opinion_policy": {"ladder": ["mine:big"]},
        },
    )

    errors = _second_opinion_errors(root)

    assert any(target == "_aitna/model-routing.json#providers.mine" for target, _ in errors)


def test_an_overlay_may_extend_the_family_vocabulary_and_use_the_new_family(tmp_path):
    root = _make_project(tmp_path)
    _write_overlay(
        root,
        {
            "second_opinion_policy": {"families": {"mimo": "Xiaomi MiMo models"}},
            "providers": {"mine": {"argv": ["mine"], "family": "mimo"}},
        },
    )
    assert _second_opinion_errors(root) == []


def test_the_overlay_checks_do_not_read_the_developer_local_overlay(tmp_path):
    root = _make_project(tmp_path)
    _write(root / "_aitna" / ".local" / "model-routing.json", json.dumps({"providers": {"x": {"family": "mimo"}}}))
    assert _second_opinion_errors(root) == []


def test_a_shipped_provider_row_with_a_family_outside_the_vocabulary_is_one_error(tmp_path):
    root = _make_project(tmp_path)
    _edit_registry(root, lambda registry: registry["providers"]["codex"].update(family="gptt"))
    errors = _second_opinion_errors(root)
    assert [target for target, _ in errors] == ["tools/model_routing/registry.json#providers"]
    assert "family 'gptt' is not in second_opinion_policy.families" in errors[0][1]


def test_a_registry_without_a_family_vocabulary_is_one_error(tmp_path):
    root = _make_project(tmp_path)
    _edit_registry(root, lambda registry: registry["second_opinion_policy"].pop("families"))
    targets = [target for target, _ in _second_opinion_errors(root)]
    assert "tools/model_routing/registry.json#second_opinion_policy" in targets


def test_verifys_overlay_merge_is_the_routing_loaders_merge():
    sys.path.insert(0, str(Path(verify.__file__).parents[1] / "tools" / "model_routing"))
    import routing

    base = {"a": {"b": 1, "c": [1, 2]}, "d": {"e": 1}, "f": 1}
    overlay = {"a": {"c": [3]}, "d": [1], "g": {"h": 2}}
    assert verify._merge_overlay(base, overlay) == routing._deep_merge(base, overlay)


def test_the_catalog_format_list_and_the_default_token_mirror_the_routing_module():
    import routing

    assert tuple(_VERIFY_DATA["routing_catalog_formats"]) == routing.CATALOG_FORMATS
    assert _VERIFY_DATA["routing_default_model_token"] == routing.default_model_token()


def test_an_overlay_row_with_aliases_and_a_known_catalog_is_accepted(tmp_path):
    root = _make_project(tmp_path)
    row = {
        "argv": ["mine", "{model}"],
        "family": "qwen",
        "models": ["big"],
        "aliases": True,
        "catalog": {"file": "~/.mine/models.json", "format": "codex-models-cache"},
    }
    _write_overlay(root, {"providers": {"mine": row}})

    assert _second_opinion_errors(root) == []


def test_the_shipped_codex_row_carries_a_catalog_verify_accepts():
    registry = json.loads(
        (Path(verify.__file__).parents[1] / "tools" / "model_routing" / "registry.json").read_text(encoding="utf-8")
    )
    row = registry["providers"]["codex"]

    assert row["aliases"] is True
    assert row["catalog"] == {"file": "~/.codex/models_cache.json", "format": "codex-models-cache"}


def test_the_retired_key_mirror_equals_the_one_the_routing_data_carries():
    routing_data = json.loads(
        (Path(verify.__file__).parents[1] / "tools" / "model_routing" / "agents.json").read_text(encoding="utf-8")
    )
    assert _VERIFY_DATA["routing_retired_second_opinion_keys"] == routing_data["retired_second_opinion_keys"]


# --------------------------------------------------------------------------------------
# C56 — consumer-total always-loaded cap (ADR 0012 F18): warn, strict exit, dynamic report
# --------------------------------------------------------------------------------------


def _always_loaded_findings(verifier):
    return [f for f in verifier.findings if f.code == "caps.always-loaded"]


_CONSUMER_CAP = always_loaded.caps()[always_loaded.consumer()]


def _pad_to_consumer_lines(root: Path, lines: int) -> None:
    """Pad the hand-owned tail of AGENTS.md so the consumer-total population has ``lines`` lines."""
    agents = root / "AGENTS.md"
    hooks = session_start_text.session_start_members(root)
    current = always_loaded.populations(agents.read_text(encoding="utf-8"), root, hooks=hooks)[
        always_loaded.consumer()
    ].lines
    padding = "\n## Notes\n" + "n\n" * (lines - current - 2)
    agents.write_text(agents.read_text(encoding="utf-8") + padding, encoding="utf-8")


@pytest.mark.parametrize(("delta", "severity"), [(-1, "ok"), (0, "ok"), (1, "warn")])
def test_consumer_always_loaded_cap_is_inclusive_and_warns_once(tmp_path, delta, severity):
    """The boundary is read from the cap the check enforces, so a re-baseline moves both together."""
    lines = _CONSUMER_CAP.lines + delta
    root = _make_project(tmp_path)
    _pad_to_consumer_lines(root, lines)
    verifier = verify.Verifier(root)
    verifier.run()
    [finding] = _always_loaded_findings(verifier)
    assert finding.severity == severity
    assert finding.message.startswith(f"consumer-total: lines={lines}/{_CONSUMER_CAP.lines} bytes=")
    assert finding.target == "AGENTS.md"


def test_consumer_always_loaded_warning_fails_only_strict_runs(tmp_path):
    root = _make_project(tmp_path)
    _pad_to_consumer_lines(root, _CONSUMER_CAP.lines + 1)
    assert verify.main(["--project-root", str(root)]) == 0
    assert verify.main(["--project-root", str(root), "--strict"]) == 1


# --------------------------------------------------------------------------------------
# the retired AITNA_ROOT variable (ADR 0022 D09): ignored, and said so while it is set
# --------------------------------------------------------------------------------------


def _ignored_environment(findings):
    return [finding for finding in findings if finding.code == "environment.aitna-root-ignored"]


def test_a_set_aitna_root_variable_is_one_warning_that_names_the_declaration_file(tmp_path):
    root = _make_project(tmp_path)
    verifier = verify.Verifier(root, aitna_root_env="tools/ai")
    verifier.run()
    (finding,) = _ignored_environment(verifier.findings)
    assert finding.severity == "warn"
    assert finding.target == "AITNA_ROOT"
    assert "tools/ai" in finding.message
    assert ".aitna-root" in finding.message
    assert ".aitna-root" in finding.fix


def test_an_unset_aitna_root_variable_raises_no_warning(tmp_path):
    root = _make_project(tmp_path)
    verifier = verify.Verifier(root)
    verifier.run()
    assert _ignored_environment(verifier.findings) == []


def test_main_reads_the_variable_from_the_environment_and_strict_fails_on_it(tmp_path, monkeypatch, capsys):
    root = _make_project(tmp_path)
    monkeypatch.delenv("AITNA_ROOT", raising=False)
    assert verify.main(["--project-root", str(root), "--strict"]) == 0
    assert "environment.aitna-root-ignored" not in capsys.readouterr().out
    monkeypatch.setenv("AITNA_ROOT", "tools/ai")
    assert verify.main(["--project-root", str(root)]) == 0
    assert "environment.aitna-root-ignored" in capsys.readouterr().out
    assert verify.main(["--project-root", str(root), "--strict"]) == 1


# --------------------------------------------------------------------------------------
# bin/verify.json — the shared verify text and tables (C102)
# --------------------------------------------------------------------------------------

_VERIFY_DATA = json.loads((Path(verify.__file__).parent / "verify.json").read_text(encoding="utf-8"))


def test_verify_data_pins_its_structure():
    """The data file is the single owner of the verify text: pin the key set and a few
    characteristic exact values so a transcription drift is caught here, not in the corpus."""
    assert set(_VERIFY_DATA) == {
        "wired_hook_scripts",
        "basic_layout_consumer_paths",
        "basic_layout_standard_paths",
        "agents_anchors",
        "vendor_pointers",
        "use_operative_globs",
        "use_operative_files",
        "dev_path_tokens",
        "skill_required_frontmatter",
        "skill_name_max",
        "skill_description_max",
        "routing_shipped_paths",
        "routing_vendors",
        "routing_semantic_fallback_keys",
        "routing_provider_keys",
        "routing_catalog_formats",
        "routing_default_model_token",
        "routing_prompt_channels",
        "routing_repo_values",
        "routing_retired_second_opinion_keys",
        "reasoner_policy_values",
        "gitignore_patterns",
        "ci_required_commands",
        # a CI job that takes akmon from a path outside the repository (C242)
        "ci_source_overrides",
        "ci_outside_source",
        "ci_outside_source_fix",
        "record_required_keys",
        "task_statuses",
        "tasks_max_lines",
        "hook_launcher_error",
        "hook_launcher_error_fix",
        # the Python verify's refusal of a record the JavaScript implementation wrote (C105)
        "python_refuses_ecosystem",
        "changelog_package_mode",
        "changelog_package_mode_fix",
        # a vendored mount's leftovers (C117, the C118 amendment of ADR 0009)
        "vendored_tree_members",
        "vendored_node_members",
        "vendored_mount_own_files",
        "vendored_leftover",
        "vendored_leftover_node",
        "vendored_leftover_fix",
        # akmon's ruff.toml in a Node project with no Python (C129)
        "ruff_without_python",
        "ruff_without_python_fix",
        # a Python-ecosystem mount in a project with no Python files (C129)
        "python_mount_without_python",
        "python_mount_without_python_fix",
        "python_mount_switch",
        # the retired AITNA_ROOT variable still set in the environment (ADR 0022 D09)
        "aitna_root_ignored",
        "aitna_root_ignored_fix",
        # the pre-0028 local/ folder and an unignored dotted layer folder (ADR 0028 D01)
        "local_layer_legacy",
        "local_layer_legacy_fix",
        "local_layer_unignored",
        "local_layer_unignored_fix",
        # the JavaScript verify's own keys (C105); this file never reads them
        "unsupported_record",
        "node_wired_hook_scripts",
        "node",
    }
    assert _VERIFY_DATA["wired_hook_scripts"][0] == "hook_core.py"
    assert _VERIFY_DATA["wired_hook_scripts"][-1] == "work-style.py"
    assert len(_VERIFY_DATA["wired_hook_scripts"]) == 16
    assert _VERIFY_DATA["task_statuses"] == ["active", "blocked", "deferred", "done"]
    assert _VERIFY_DATA["tasks_max_lines"] == 200
    assert _VERIFY_DATA["skill_name_max"] == 64
    assert _VERIFY_DATA["skill_description_max"] == 1024
    assert _VERIFY_DATA["skill_required_frontmatter"] == ["name", "description", "metadata.owner"]
    assert list(_VERIFY_DATA["agents_anchors"]) == ["package", "mounted"]
    assert len(_VERIFY_DATA["agents_anchors"]["package"]) == 7
    assert len(_VERIFY_DATA["agents_anchors"]["mounted"]) == 7
    assert _VERIFY_DATA["agents_anchors"]["mounted"]["model link"] == "{{akmon}}/README.md"
    # the block heading is filled from its single owner (common/always_loaded), never copied here
    assert _VERIFY_DATA["agents_anchors"]["package"]["akmon block"] == "{{heading}}"
    assert _VERIFY_DATA["agents_anchors"]["mounted"]["akmon block"] == "{{heading}}"
    assert _VERIFY_DATA["vendor_pointers"]["CLAUDE.md"] == ["AGENTS.md", "@AGENTS.md"]
    assert _VERIFY_DATA["gitignore_patterns"] == {
        "env_secret": "*.env",
        "env_example_keep": "!*.env.example",
        "pycache": "__pycache__",
    }
    assert _VERIFY_DATA["ci_required_commands"]["package"] == ["akmon sync --check", "akmon verify --strict"]
    assert _VERIFY_DATA["record_required_keys"] == ["akmon_version", "attached_archetype", "last_realign"]
    assert _VERIFY_DATA["hook_launcher_error"].startswith("generated hook wiring calls {{relative}}")


def test_verify_data_loader_reads_exactly_the_verify_json(monkeypatch):
    """The loader reads ``verify.json`` beside ``verify.py`` — the path the wheel, the
    self-CI fixture and the corpus snapshot all place the file at."""
    seen: list[Path] = []
    real_read = verify.jsondata.read

    def spy(path):
        seen.append(path)
        return real_read(path)

    monkeypatch.setattr(verify.jsondata, "read", spy)
    assert verify.wired_hook_scripts()
    assert seen == [Path(verify.__file__).parent / "verify.json"]


def test_one_verify_run_reads_each_data_file_once(monkeypatch, capsys):
    """The entry point reads ``verify.json`` and ``sync.json`` once and passes them down (C102):
    no check, however many findings or skills it walks, reads a data file of its own accord."""
    seen: list[str] = []
    real_read = verify.jsondata.read

    def spy(path):
        seen.append(Path(path).name)
        return real_read(path)

    monkeypatch.setattr(verify.jsondata, "read", spy)
    verify.main(["--project-root", str(_AKMON_ROOT)])
    capsys.readouterr()
    assert seen.count("verify.json") == 1
    assert seen.count("sync.json") == 1
    # one for the Verifier's recorded findings, one for the printed report
    assert seen.count("findings.json") == 2


def test_verify_data_file_error_propagates_uncaught(monkeypatch, tmp_path):
    """A missing or broken ``verify.json`` is a loud failure, not a swallowed one — from the
    standalone reader and from the entry point that reads it for a run."""

    def broken_read(path):
        raise verify.jsondata.DataFileError(f"akmon data file missing: {path}")

    monkeypatch.setattr(verify.jsondata, "read", broken_read)
    with pytest.raises(verify.jsondata.DataFileError, match=r"verify\.json"):
        verify.wired_hook_scripts()
    with pytest.raises(verify.jsondata.DataFileError, match=r"verify\.json"):
        verify.Verifier(tmp_path)


# The text patterns carry re.ASCII (C105, the C103 twin rule); js/bin/verify.mjs pins the same rows.
@pytest.mark.parametrize(
    ("name", "text", "found"),
    [
        ("_DATE_RE", "2026-10-11", True),
        ("_DATE_RE", "\u0662\u0660\u0662\u0666-\u0661\u0660-\u0661\u0661", False),
        ("_DATE_RE", "é2026-10-11", True),
        ("_DELEGATION_DEFAULT_RE", "Delegation is the default", True),
        ("_DELEGATION_DEFAULT_RE", "delegation\xa0is the default", False),
        ("_DELEGATION_DEFAULT_RE", "delegation is the defaulté", True),
        ("_NUMBERED_DR_RE", "ADR 12", True),
        ("_NUMBERED_DR_RE", "ADR-0020", True),
        ("_NUMBERED_DR_RE", "ADR\xa012", False),
        ("_NUMBERED_DR_RE", "ADR\u0661\u0662", False),
        ("_ROADMAP_CITE_RE", "ROADMAP O1", True),
        ("_ROADMAP_CITE_RE", "ROADMAP\u3000O1", False),
        ("_DEV_NAME_RE", "éself_ci", True),
        ("_DEV_NAME_RE", "self_ciß", True),
        ("_DEV_NAME_RE", "xself_ci", False),
        ("_LEGACY_OWNER_ANCHOR_RE", "**D2** — the owner verifies", True),
        ("_LEGACY_OWNER_ANCHOR_RE", "**D2**\xa0— the owner verifies", False),
    ],
)
def test_verify_text_patterns_are_ascii(name, text, found):
    assert bool(getattr(verify, name).search(text)) is found


# --------------------------------------------------------------------------------------
# profile imports (C127): agents.profile-import, agents.language-profile
# --------------------------------------------------------------------------------------


def _profile_findings(root: Path) -> list:
    verifier = verify.Verifier(root)
    verifier.check_profile_imports()
    return verifier.findings


def _mounted_with_profiles(tmp_path: Path, imports: str) -> Path:
    root = _make_project(tmp_path)
    for name in ("python.md", "js.md"):
        _write(root / "_aitna" / "akmon" / "profiles" / name)
    _write(root / "AGENTS.md", AGENTS_MD + "\n@_aitna/akmon/guardrails/_common.md\n" + imports)
    return root


def _package_root(tmp_path: Path, imports: str, *, archetype: str = "unclassified") -> Path:
    _write(tmp_path / "AGENTS.md", AGENTS_MD + "\n@_aitna/.akmon/guardrails/_common.md\n" + imports)
    _write(tmp_path / "_aitna" / ".akmon.toml", f'mount = "package"\nattached_archetype = "{archetype}"\n')
    return tmp_path


def test_profile_imports_resolve_and_cover_the_language(tmp_path):
    root = _mounted_with_profiles(tmp_path, "@_aitna/akmon/profiles/python.md\n")
    _write(root / "pyproject.toml", "[project]\n")
    findings = _profile_findings(root)
    assert [(finding.severity, finding.code) for finding in findings] == [
        ("ok", "agents.profile-import"),
        ("ok", "agents.language-profile"),
    ]


def test_profile_import_under_the_vendored_prefix_in_a_package_attach_warns(tmp_path):
    """The consumer's case: the mounted spelling in a package attach loads nothing."""
    root = _package_root(tmp_path, "@_aitna/akmon/profiles/js.md\n")
    (root / "package.json").write_text("{}\n", encoding="utf-8")
    findings = [finding for finding in _profile_findings(root) if finding.code == "agents.profile-import"]
    assert [finding.severity for finding in findings] == ["warn"]
    assert findings[0].message == (
        "AGENTS.md imports @_aitna/akmon/profiles/js.md, which resolves to nothing: "
        "a package attach imports the standard's files from @_aitna/.akmon/"
    )
    assert (
        findings[0].fix
        == "Replace the line @_aitna/akmon/profiles/js.md with @_aitna/.akmon/profiles/js.md in AGENTS.md."
    )
    # the language check counts the import: the wrong spelling is this finding's, not a second one
    assert ("ok", "agents.language-profile") in [(f.severity, f.code) for f in _profile_findings(root)]


def test_profile_import_the_standard_does_not_ship_warns(tmp_path):
    root = _mounted_with_profiles(tmp_path, "@_aitna/akmon/profiles/rust.md\n")
    findings = _profile_findings(root)
    assert findings[0].severity == "warn"
    assert findings[0].message == (
        "AGENTS.md imports @_aitna/akmon/profiles/rust.md, a profile the standard does not ship, so it loads nothing"
    )
    assert findings[0].fix == (
        "Remove the line @_aitna/akmon/profiles/rust.md from AGENTS.md, or import a profile the standard ships "
        "(js.md, python.md)."
    )


def test_profile_import_of_a_project_file_is_left_alone(tmp_path):
    root = _mounted_with_profiles(tmp_path, "@docs/profiles/python.md\n")
    _write(root / "docs" / "profiles" / "python.md")
    first = _profile_findings(root)[0]
    assert (first.severity, first.code) == ("ok", "agents.profile-import")


def test_profile_import_of_a_project_file_the_standard_does_not_ship_is_left_alone(tmp_path):
    """ADR-0014/D02: a project's own profile loads whatever its name, so neither warning fires."""
    root = _mounted_with_profiles(tmp_path, "@docs/profiles/house.md\n")
    _write(root / "docs" / "profiles" / "house.md")
    findings = [finding for finding in _profile_findings(root) if finding.code == "agents.profile-import"]
    assert [finding.severity for finding in findings] == ["ok"]


def test_profile_import_of_a_missing_project_file_the_standard_does_not_ship_warns(tmp_path):
    root = _mounted_with_profiles(tmp_path, "@docs/profiles/house.md\n")
    findings = [finding for finding in _profile_findings(root) if finding.code == "agents.profile-import"]
    assert [finding.severity for finding in findings] == ["warn"]
    assert findings[0].message == (
        "AGENTS.md imports @docs/profiles/house.md, a profile the standard does not ship, so it loads nothing"
    )


def test_quoted_profile_import_is_not_an_import(tmp_path):
    root = _mounted_with_profiles(tmp_path, "Add one (`@_aitna/.akmon/profiles/<name>.md`).\n")
    _write(root / "pyproject.toml", "[project]\n")
    findings = _profile_findings(root)
    assert [(f.severity, f.code) for f in findings] == [
        ("ok", "agents.profile-import"),
        ("warn", "agents.language-profile"),
    ]
    assert findings[1].message == (
        "AGENTS.md imports no python.md language profile, though pyproject.toml names the project's language"
    )
    assert findings[1].fix == (
        "Add the line @_aitna/akmon/profiles/python.md to the AGENTS.md akmon block, right after the _common.md import."
    )


def test_a_cargo_manifest_without_the_rust_import_warns_with_the_line(tmp_path):
    root = _package_root(tmp_path, "")
    _write(root / "Cargo.toml", '[package]\nname = "demo"\n')
    findings = [finding for finding in _profile_findings(root) if finding.code == "agents.language-profile"]
    assert [finding.severity for finding in findings] == ["warn"]
    assert findings[0].message == (
        "AGENTS.md imports no rust.md language profile, though Cargo.toml names the project's language"
    )
    assert "Add the line @_aitna/.akmon/profiles/rust.md " in findings[0].fix


def test_language_profile_from_the_record_warns_with_the_package_line(tmp_path):
    root = _package_root(tmp_path, "", archetype="service/typescript")
    findings = [finding for finding in _profile_findings(root) if finding.code == "agents.language-profile"]
    assert [finding.severity for finding in findings] == ["warn"]
    assert findings[0].message == (
        "AGENTS.md imports no js.md language profile, though _aitna/.akmon.toml attached_archetype "
        '"service/typescript" names the project\'s language'
    )
    assert "Add the line @_aitna/.akmon/profiles/js.md " in findings[0].fix


def test_both_manifests_want_both_profiles(tmp_path):
    root = _package_root(tmp_path, "@_aitna/.akmon/profiles/js.md\n")
    _write(root / "pyproject.toml", "[project]\n")
    _write(root / "package.json", "{}\n")
    warned = [f.fix for f in _profile_findings(root) if f.severity == "warn"]
    assert warned == [
        "Add the line @_aitna/.akmon/profiles/python.md to the AGENTS.md akmon block, "
        "right after the _common.md import."
    ]


def test_unknown_language_wants_no_profile(tmp_path):
    root = _package_root(tmp_path, "", archetype="custom/cobol")
    assert {f.severity for f in _profile_findings(root)} == {"ok"}


# --------------------------------------------------------------------------------------
# ADR-0024/D17: the `efforts` row and `model@effort` entries
# --------------------------------------------------------------------------------------

_EFFORTS = {"flag": "--thinking {effort}", "levels": ["low", "high"]}


@pytest.mark.parametrize(
    ("row", "fragment"),
    [
        (
            {"argv": ["mine", "{model}"], "family": "qwen", "efforts": "high"},
            "efforts must be an object with a flag holding {effort} and a non-empty list of unique levels",
        ),
        (
            {"argv": ["mine", "{model}"], "family": "qwen", "efforts": {"flag": "--t {effort}", "levels": []}},
            "efforts must be an object with a flag holding {effort}",
        ),
        (
            {"argv": ["mine", "{model}"], "family": "qwen", "efforts": {"flag": "--t {effort}", "levels": ["a", "a"]}},
            "efforts must be an object with a flag holding {effort}",
        ),
        (
            {"argv": ["mine", "{model}"], "family": "qwen", "efforts": {"flag": "--t", "levels": ["a"]}},
            "efforts must be an object with a flag holding {effort}",
        ),
        (
            {"argv": ["mine", "{model}"], "family": "qwen", "efforts": {"flag": "--t {effort}", "levels": ["a", 3]}},
            "efforts must be an object with a flag holding {effort}",
        ),
        (
            {"argv": ["mine", "{model}"], "family": "qwen", "models": ["m@max"], "efforts": _EFFORTS},
            "models entry 'm@max' names the effort 'max', which is not one of: low, high",
        ),
        (
            {"argv": ["mine", "{model}"], "family": "qwen", "models": ["m@high"]},
            "models entry 'm@high' carries an effort, but the row declares no efforts",
        ),
        (
            {"argv": ["mine", "{model}"], "family": "qwen", "models": ["default@high"], "efforts": _EFFORTS},
            "models must not list the reserved token 'default'",
        ),
    ],
)
def test_an_overlay_row_with_a_bad_efforts_declaration_is_one_error_naming_the_row(tmp_path, row, fragment):
    root = _make_project(tmp_path)
    _write_overlay(root, {"providers": {"mine": row}})

    errors = _second_opinion_errors(root)

    assert [target for target, _ in errors] == ["_aitna/model-routing.json#providers.mine"]
    assert fragment in errors[0][1]


def test_an_overlay_row_with_efforts_and_effort_entries_is_accepted(tmp_path):
    root = _make_project(tmp_path)
    row = {"argv": ["mine", "{model}"], "family": "qwen", "models": ["m", "m@high"], "efforts": _EFFORTS}
    _write_overlay(root, {"providers": {"mine": row}})

    assert _second_opinion_errors(root) == []


# --------------------------------------------------------------------------------------
# A85.2: a row's `write_fence`, the whole argv of a write launch
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize("fence", ["mine --write", [], [""], ["mine", ""], ["mine", 3], {"argv": ["mine"]}])
def test_an_overlay_row_with_a_bad_write_fence_is_one_error_naming_the_row(tmp_path, fence):
    root = _make_project(tmp_path)
    row = {"argv": ["mine", "{model}"], "family": "qwen", "write_fence": fence}
    _write_overlay(root, {"providers": {"mine": row}})

    errors = _second_opinion_errors(root)

    assert [target for target, _ in errors] == ["_aitna/model-routing.json#providers.mine"]
    assert "write_fence must be a non-empty list of non-empty strings" in errors[0][1]


def test_an_overlay_row_with_a_write_fence_is_accepted(tmp_path):
    root = _make_project(tmp_path)
    row = {"argv": ["mine", "{model}"], "family": "qwen", "write_fence": ["mine", "--write", "{model}"]}
    _write_overlay(root, {"providers": {"mine": row}})

    assert _second_opinion_errors(root) == []


@pytest.mark.parametrize("key", ["env_names", "env_prefixes"])
@pytest.mark.parametrize("value", [["A"], {"A": "yes"}, {"": True}])
def test_an_overlay_row_with_a_bad_environment_table_is_one_error_naming_the_row(tmp_path, key, value):
    root = _make_project(tmp_path)
    _write_overlay(root, {"providers": {"mine": {"argv": ["mine"], "family": "qwen", key: value}}})

    errors = _second_opinion_errors(root)

    assert [target for target, _ in errors] == ["_aitna/model-routing.json#providers.mine"]
    assert f"{key} must be an object of non-empty names to true or false" in errors[0][1]


def test_an_overlay_addition_to_the_common_environment_table_is_checked(tmp_path):
    root = _make_project(tmp_path)
    _write_overlay(root, {"opinion_env": {"names": {"TEAM_PROXY": True}}})
    assert _second_opinion_errors(root) == []

    _write_overlay(root, {"opinion_env": {"prefixes": ["CORP_"]}})
    errors = _second_opinion_errors(root)

    assert [target for target, _ in errors] == ["_aitna/model-routing.json#opinion_env"]
    assert "prefixes must be an object" in errors[0][1]
