"""Unit tests for the model-routing core (``tools/model_routing/routing.py``) and init tool.

These build throwaway project trees under ``tmp_path``; nothing touches the real repo.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import pytest

_AKMON = next(
    parent for parent in Path(__file__).resolve().parents if (parent / "hooks").is_dir() and (parent / "bin").is_dir()
)
_ROUTING_DIR = _AKMON / "tools" / "model_routing"
if str(_ROUTING_DIR) not in sys.path:
    sys.path.insert(0, str(_ROUTING_DIR))

import routing  # noqa: E402

from common import jsondata  # noqa: E402
from common import project_root as project_roots  # noqa: E402


def _load_init():
    spec = importlib.util.spec_from_file_location("model_routing_init", _ROUTING_DIR / "init.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


REGISTRY = json.loads((_ROUTING_DIR / "registry.json").read_text(encoding="utf-8"))
# A vendor that commits no ladder: the only way to reach the semantic labels (ADR-0004/D04).
SEMANTIC_REGISTRY = json.loads(json.dumps(REGISTRY))
for _vendor in ("anthropic", "openai"):
    del SEMANTIC_REGISTRY[_vendor]["harness_rungs"]
    del SEMANTIC_REGISTRY[_vendor]["auditor_only_rungs"]


# --------------------------------------------------------------------------------------
# compute_binding
# --------------------------------------------------------------------------------------


def test_binding_from_local_available_list_top_orchestrator():
    binding = routing.compute_binding(REGISTRY, "large", available=["small", "medium", "large"])
    assert binding.reasoner == "large"
    assert binding.auditor == "large"
    assert binding.worker == "small"
    assert binding.mid == "medium"
    assert binding.escalation == ("medium",)
    assert binding.warning is None


def test_binding_reasoner_follows_orchestrator_rung():
    """Dynamic reasoner: defaults to the orchestrator's own rung, not the top rung."""
    binding = routing.compute_binding(REGISTRY, "medium", available=["small", "medium", "large"])
    assert binding.reasoner == "medium"
    assert binding.auditor == "large"  # auditor stays pinned to the top rung


def test_binding_auditor_pinned_to_top_regardless_of_orchestrator():
    for orchestrator in ("small", "medium", "large"):
        binding = routing.compute_binding(REGISTRY, orchestrator, available=["small", "medium", "large"])
        assert binding.auditor == "large"


def test_binding_corridor_below_floor_warns():
    binding = routing.compute_binding(REGISTRY, "sonnet", available=["haiku", "sonnet", "opus", "fable"])
    assert binding.warning is not None
    assert "below the orchestration floor (opus)" in binding.warning
    # The binding itself is unchanged — the warning is advisory only; fable is auditor-only.
    assert binding.auditor == "opus"


def test_binding_corridor_healthy_orchestrator_is_silent():
    binding = routing.compute_binding(REGISTRY, "opus", available=["haiku", "sonnet", "opus", "fable"])
    assert binding.warning is None


def test_binding_corridor_reserved_top_rung_warns_wasteful():
    # The shipped floor is the top of the ladder, so lower the floor to open the wasteful arm.
    registry = json.loads(json.dumps(REGISTRY))
    registry["anthropic"]["selection_policy"]["orchestrator_floor"] = "sonnet"
    binding = routing.compute_binding(registry, "opus")
    assert binding.warning is not None
    assert "reserved top rung" in binding.warning
    assert "/model down to sonnet" in binding.warning


def test_binding_corridor_collapse_to_floor_without_top_is_silent():
    # fable unavailable: the ladder tops out at the floor → floor == top → no warning,
    # and every high tier collapses to the floor (the accepted degraded mode).
    binding = routing.compute_binding(REGISTRY, "opus", available=["haiku", "sonnet", "opus"])
    assert binding.warning is None
    assert binding.reasoner == "opus"
    assert binding.auditor == "opus"


def test_binding_corridor_disabled_when_floor_not_in_ladder():
    # An abstract ladder without the named floor alias: nothing to rank against → silent.
    binding = routing.compute_binding(REGISTRY, "medium", available=["small", "medium", "large"])
    assert binding.warning is None


def test_binding_openai_keeps_relative_highest_floor():
    binding = routing.compute_binding(REGISTRY, "medium", available=["small", "medium", "large"], vendor="openai")
    assert binding.warning is not None
    assert "below the orchestration floor (large)" in binding.warning


def test_binding_unknown_orchestrator_warns_without_ranking():
    binding = routing.compute_binding(REGISTRY, "mystery-model", available=["small", "medium", "large"])
    assert binding.warning is not None
    assert "not in the discovered model list" in binding.warning


def test_binding_reasoner_falls_back_to_top_for_unknown_orchestrator():
    binding = routing.compute_binding(REGISTRY, "mystery-model", available=["small", "medium", "large"])
    assert binding.reasoner == "large"


def test_binding_available_filter_caps_reasoner_and_auditor():
    binding = routing.compute_binding(REGISTRY, "medium", available=["small", "medium"])
    assert binding.reasoner == "medium"
    assert binding.auditor == "medium"
    assert binding.worker == "small"
    assert binding.mid == "medium"
    assert binding.escalation == ()


def test_binding_single_rung_collapses_all_tiers():
    binding = routing.compute_binding(REGISTRY, "only", available=["only"])
    assert (binding.reasoner, binding.worker, binding.mid, binding.auditor) == ("only", "only", "only", "only")


def test_binding_openai_policy_for_codex_models():
    binding = routing.compute_binding(REGISTRY, "large", available=["small", "medium", "large"], vendor="openai")
    assert binding.vendor == "openai"
    assert binding.reasoner == "large"
    assert binding.auditor == "large"
    assert binding.worker == "small"
    assert binding.mid == "medium"
    assert binding.escalation == ("medium",)
    assert not hasattr(binding, "second_opinion_cli")


def test_binding_without_available_uses_semantic_fallback_and_omits_agent_models():
    binding = routing.compute_binding(SEMANTIC_REGISTRY, "strongest")
    files = routing.generated_agent_files(SEMANTIC_REGISTRY, binding)

    assert binding.semantic_fallback is True
    assert binding.worker == "worker"
    assert binding.mid == "mid"
    assert binding.reasoner == "strongest"
    assert binding.auditor == "strongest"
    assert binding.warning is not None
    assert "orchestrator's model" in binding.warning
    assert "model:" not in files[".claude/agents/k_explorer.md"]


def test_task_kind_floors_resolve_the_corridor_boundary():
    """C32 review: the shipped quant-derivation floor is the vendor's orchestration floor."""
    assert routing.task_kind_floors(REGISTRY, ["haiku", "sonnet", "opus", "fable"]) == {"quant-derivation": "opus"}
    # openai keeps the relative "highest" corridor floor, so the task-kind floor is its top rung.
    assert routing.task_kind_floors(REGISTRY, ["small", "medium", "large"], "openai") == {"quant-derivation": "large"}
    # A ladder without the named floor alias disables the corridor, and the kind floor with it.
    assert routing.task_kind_floors(REGISTRY, ["small", "medium", "large"]) == {}


def test_task_kind_floors_resolves_highest():
    registry = {"task_kinds": {"k": {"floor": "highest"}}}
    assert routing.task_kind_floors(registry, ["small", "medium", "large"]) == {"k": "large"}


def test_a_healthy_binding_opens_no_floor_gap():
    """C32 review: haiku/sonnet/opus/fable with the orchestrator on opus is the corridor's centre."""
    ladder = ["haiku", "sonnet", "opus", "fable"]
    binding = routing.compute_binding(REGISTRY, "opus", available=ladder)
    config = routing.local_config(binding, REGISTRY, second_opinion=False, available=ladder)
    assert binding.warning is None
    assert routing.floor_gaps(config) == []
    assert routing.delegation_floor_warning(config, "k_reasoner", None) is None


def test_task_kind_floors_empty_without_rungs():
    assert routing.task_kind_floors(REGISTRY, []) == {}


# --------------------------------------------------------------------------------------
# registry loading: overlay merge + hash
# --------------------------------------------------------------------------------------


def _make_project(tmp_path: Path) -> Path:
    (tmp_path / "AGENTS.md").write_text("# AGENTS\n", encoding="utf-8")
    akmon = tmp_path / "_aitna" / "akmon" / "tools" / "model_routing"
    akmon.mkdir(parents=True)
    (akmon / "registry.json").write_text(json.dumps(REGISTRY), encoding="utf-8")
    return tmp_path


def test_overlay_deep_merges_and_changes_hash(tmp_path):
    root = _make_project(tmp_path)
    akmon_dir = root / "_aitna" / "akmon"
    base = routing.load_registry(akmon_dir, root)
    base_hash = routing.registry_hash(base)

    overlay = {
        "anthropic": {"semantic_fallback": {"worker": "local-worker"}},
        "briefs": {"k_explorer": "Project note."},
    }
    routing.overlay_path(root).write_text(json.dumps(overlay), encoding="utf-8")
    merged = routing.load_registry(akmon_dir, root)

    assert merged["anthropic"]["semantic_fallback"]["worker"] == "local-worker"
    assert merged["anthropic"]["selection_policy"] == REGISTRY["anthropic"]["selection_policy"]  # untouched by merge
    assert merged["briefs"]["k_explorer"] == "Project note."
    assert routing.registry_hash(merged) != base_hash


def _write_local_overlay(root: Path, data: object) -> Path:
    path = routing.local_overlay_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return path


def test_local_overlay_path_sits_under_the_dev_layers_local_folder(tmp_path):
    assert routing.local_overlay_path(tmp_path) == tmp_path / "_aitna" / ".local" / "model-routing.json"
    (tmp_path / ".aitna-root").write_text("meta\n", encoding="utf-8")
    assert routing.local_overlay_path(tmp_path) == tmp_path / "meta" / ".local" / "model-routing.json"


def test_local_overlay_is_the_strongest_layer_and_a_ladder_is_replaced_whole(tmp_path):
    root = _make_project(tmp_path)
    akmon_dir = root / "_aitna" / "akmon"
    routing.overlay_path(root).write_text(
        json.dumps(
            {
                "second_opinion_policy": {"ladder": ["claude", "codex"], "model_rule": "max"},
                "anthropic": {"semantic_fallback": {"worker": "project-worker"}},
            }
        ),
        encoding="utf-8",
    )
    _write_local_overlay(
        root,
        {
            "second_opinion_policy": {"ladder": ["codex"]},
            "anthropic": {"semantic_fallback": {"worker": "local-worker"}},
            "briefs": {"k_explorer": "Mine."},
        },
    )

    merged = routing.load_registry(akmon_dir, root)

    assert merged["second_opinion_policy"]["ladder"] == ["codex"]  # replaced whole, not appended or interleaved
    assert merged["second_opinion_policy"]["model_rule"] == "max"  # a sibling key the local layer omits survives
    assert merged["anthropic"]["semantic_fallback"]["worker"] == "local-worker"
    assert (
        merged["anthropic"]["semantic_fallback"]["reasoner"] == REGISTRY["anthropic"]["semantic_fallback"]["reasoner"]
    )
    assert merged["briefs"] == {"k_explorer": "Mine."}


def test_local_overlay_alone_merges_over_the_shipped_registry(tmp_path):
    root = _make_project(tmp_path)
    _write_local_overlay(root, {"briefs": {"k_explorer": "Mine."}})
    assert routing.load_registry(root / "_aitna" / "akmon", root)["briefs"] == {"k_explorer": "Mine."}


def test_a_missing_or_directory_local_overlay_is_no_layer(tmp_path):
    root = _make_project(tmp_path)
    akmon_dir = root / "_aitna" / "akmon"
    base = routing.load_registry(akmon_dir, root)
    routing.local_overlay_path(root).mkdir(parents=True)
    assert routing.load_registry(akmon_dir, root) == base


def test_the_registry_hash_covers_the_local_overlay_so_editing_it_makes_the_config_stale(tmp_path):
    root = _make_project(tmp_path)
    akmon_dir = root / "_aitna" / "akmon"
    before = routing.load_registry(akmon_dir, root)
    config = {"registry_hash": routing.registry_hash(before), "orchestrator": "large"}
    assert routing.staleness(config, before, None) is None

    _write_local_overlay(root, {"second_opinion_policy": {"ladder": ["codex"]}})
    after = routing.load_registry(akmon_dir, root)

    assert routing.registry_hash(after) != routing.registry_hash(before)
    assert "registry" in routing.staleness(config, after, None)


@pytest.mark.parametrize("layer", ["project", "local"])
@pytest.mark.parametrize("content", ["{ not json", "[1, 2]"])
def test_an_unreadable_overlay_layer_raises_a_named_error_quoting_its_file(tmp_path, layer, content):
    root = _make_project(tmp_path)
    if layer == "project":
        routing.overlay_path(root).write_text(content, encoding="utf-8")
        expected = "_aitna/model-routing.json"
    else:
        _write_local_overlay(root, content)
        expected = "_aitna/.local/model-routing.json"

    with pytest.raises(routing.OverlayError) as caught:
        routing.load_registry(root / "_aitna" / "akmon", root)

    message = str(caught.value)
    assert expected in message
    assert "\n" not in message  # one line


def test_a_retired_key_names_the_local_layer_that_holds_it(tmp_path):
    root = _make_project(tmp_path)
    routing.overlay_path(root).write_text(json.dumps({"briefs": {}}), encoding="utf-8")
    _write_local_overlay(root, {"second_opinion_policy": {"diversity_ladder": []}})
    registry = routing.load_registry(root / "_aitna" / "akmon", root)

    with pytest.raises(routing.RetiredKeyError) as caught:
        routing.refuse_retired_keys(registry, {}, root, layered=True)

    message = str(caught.value)
    assert "_aitna/.local/model-routing.json" in message
    assert "_aitna/model-routing.json " not in message  # the project layer is clean and not blamed
    assert "second_opinion_policy.diversity_ladder" in message


def test_a_retired_key_names_the_project_layer_that_holds_it(tmp_path):
    root = _make_project(tmp_path)
    routing.overlay_path(root).write_text(
        json.dumps({"openai": {"second_opinion": {"report_dir": "x"}}}), encoding="utf-8"
    )
    _write_local_overlay(root, {"briefs": {}})
    registry = routing.load_registry(root / "_aitna" / "akmon", root)

    with pytest.raises(routing.RetiredKeyError) as caught:
        routing.refuse_retired_keys(registry, {}, root, layered=True)

    assert "_aitna/model-routing.json" in str(caught.value)
    assert ".local/model-routing.json" not in str(caught.value)


def test_a_retired_key_without_a_project_root_names_both_candidate_layers():
    registry = json.loads(json.dumps(REGISTRY))
    registry["openai"]["second_opinion"] = {"report_dir": "x"}

    with pytest.raises(routing.RetiredKeyError) as caught:
        routing.refuse_retired_keys(registry, {}, None)

    message = str(caught.value)
    assert "_aitna/.local/model-routing.json" in message
    assert "_aitna/model-routing.json" in message


def test_an_unlayered_refusal_names_both_files_under_the_declared_dev_root(tmp_path):
    (tmp_path / ".aitna-root").write_text("tools/ai\n", encoding="utf-8")
    registry = json.loads(json.dumps(REGISTRY))
    registry["openai"]["second_opinion"] = {"report_dir": "x"}

    with pytest.raises(routing.RetiredKeyError) as caught:
        routing.refuse_retired_keys(registry, {}, tmp_path)

    message = str(caught.value)
    assert "tools/ai/.local/model-routing.json" in message
    assert "tools/ai/model-routing.json" in message
    assert "_aitna" not in message


def test_init_reads_the_local_overlay_and_records_its_hash(tmp_path):
    root = _make_project(tmp_path)
    _write_local_overlay(root, {"second_opinion_policy": {"ladder": ["codex"]}})

    assert _load_init().main(["--project-root", str(root), "--orchestrator", "opus"]) == 0

    config = json.loads((root / ".claude" / "model-routing.local.json").read_text(encoding="utf-8"))
    merged = routing.load_registry(root / "_aitna" / "akmon", root)
    assert merged["second_opinion_policy"]["ladder"] == ["codex"]
    assert config["registry_hash"] == routing.registry_hash(merged)


def test_init_refuses_a_retired_key_in_the_local_overlay_and_names_that_file(tmp_path, capsys):
    root = _make_project(tmp_path)
    _write_local_overlay(root, {"second_opinion_policy": {"diversity_ladder": []}})

    assert _load_init().main(["--project-root", str(root), "--orchestrator", "opus"]) == 2

    assert "_aitna/.local/model-routing.json" in capsys.readouterr().err
    assert not (root / ".claude" / "model-routing.local.json").exists()


@pytest.mark.parametrize("layer", ["_aitna/model-routing.json", "_aitna/.local/model-routing.json"])
@pytest.mark.parametrize("content", ["{ not json", "[1, 2]"])
def test_init_reports_an_overlay_that_is_not_a_json_object_as_one_error_line(tmp_path, capsys, layer, content):
    root = _make_project(tmp_path)
    (root / layer).parent.mkdir(parents=True, exist_ok=True)
    (root / layer).write_text(content, encoding="utf-8")

    assert _load_init().main(["--project-root", str(root), "--orchestrator", "opus"]) == 2

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        f"error: the routing overlay {layer} is not a valid JSON object;"
        " repair or delete it (it is hand-owned, so akmon never rewrites it)\n"
    )
    assert not (root / ".claude").exists()


# --------------------------------------------------------------------------------------
# generated agents
# --------------------------------------------------------------------------------------


def test_generated_agents_cover_all_specs_with_models():
    binding = routing.compute_binding(REGISTRY, "large", available=["small", "medium", "large"])
    files = routing.generated_agent_files(REGISTRY, binding)
    assert set(files) == {
        ".claude/agents/k_explorer.md",
        ".claude/agents/k_mechanic.md",
        ".claude/agents/k_validator.md",
        ".claude/agents/k_implementer.md",
        ".claude/agents/k_reasoner.md",
        ".claude/agents/k_auditor.md",
    }
    assert "model: small" in files[".claude/agents/k_explorer.md"]
    assert "model: medium" in files[".claude/agents/k_implementer.md"]
    assert "model: large" in files[".claude/agents/k_reasoner.md"]
    assert "model: large" in files[".claude/agents/k_auditor.md"]
    for content in files.values():
        assert content.startswith("---\n")
        assert routing.generated_banner() in content


def test_generated_k_auditor_is_read_only():
    binding = routing.compute_binding(REGISTRY, "large", available=["small", "medium", "large"])
    files = routing.generated_agent_files(REGISTRY, binding)
    content = files[".claude/agents/k_auditor.md"]
    assert "tools: Read, Grep, Glob, Bash" in content


def test_generated_agent_appends_overlay_brief():
    binding = routing.compute_binding(REGISTRY, "large", available=["small", "medium", "large"])
    registry = dict(REGISTRY, briefs={"k_implementer": "Use the project data dictionary."})
    files = routing.generated_agent_files(registry, binding)
    assert "Use the project data dictionary." in files[".claude/agents/k_implementer.md"]
    assert "project data dictionary" not in files[".claude/agents/k_mechanic.md"]


def test_generated_agent_brief_survives_the_agent_name_notation_change():
    """An overlay written before ADR 0011 keys its briefs ``k-*``; the specs are now ``k_*``.

    The consumer's file is hand-authored and not regenerated by anything, so the lookup —
    not the file — has to absorb the notation change. Otherwise one init drops the brief and
    ``remove_obsolete_agents`` deletes the ``k-*.md`` that still carried it (C50).
    """
    binding = routing.compute_binding(REGISTRY, "large", available=["small", "medium", "large"])
    unmigrated = dict(
        REGISTRY,
        briefs={"k-mechanic": "Run commands with `uv run`.", "K-Implementer": "Use the project data dictionary."},
    )
    files = routing.generated_agent_files(unmigrated, binding)
    assert "Run commands with `uv run`." in files[".claude/agents/k_mechanic.md"]
    assert "Use the project data dictionary." in files[".claude/agents/k_implementer.md"]
    assert "uv run" not in files[".claude/agents/k_implementer.md"]


def test_overlay_brief_key_tolerance_covers_whitespace_but_not_spelling():
    """The owner-verified tolerance line (D2-16 b): invisible differences are forgiven.

    ``agent_key`` strips before folding, so a key padded by hand still resolves — padding does
    not survive a diff, and a lookup failing on it is far harder to diagnose than to hold. A
    difference in significant characters, an internal space included, still fails.
    """
    binding = routing.compute_binding(REGISTRY, "large", available=["small", "medium", "large"])
    padded = dict(REGISTRY, briefs={"  K-Mechanic \t": "Run commands with `uv run`."})
    files = routing.generated_agent_files(padded, binding)
    assert "Run commands with `uv run`." in files[".claude/agents/k_mechanic.md"]

    internal_space = dict(REGISTRY, briefs={"k mechanic": "a space is not a notation difference"})
    with pytest.raises(routing.BriefError, match="matches no agent"):
        routing.resolve_briefs(internal_space)


def test_unmatched_overlay_brief_key_is_an_error_not_an_empty_brief():
    binding = routing.compute_binding(REGISTRY, "large", available=["small", "medium", "large"])
    registry = dict(REGISTRY, briefs={"k_mechnic": "typo'd key"})
    with pytest.raises(routing.BriefError, match="matches no agent"):
        routing.generated_agent_files(registry, binding)


def test_overlay_briefs_colliding_on_one_agent_are_an_error():
    """``k-mechanic`` and ``k_mechanic`` in one overlay: which text wins would be arbitrary."""
    registry = dict(REGISTRY, briefs={"k-mechanic": "old", "k_mechanic": "new"})
    with pytest.raises(routing.BriefError, match="both resolve to 'k_mechanic'"):
        routing.resolve_briefs(registry)


@pytest.mark.parametrize("briefs", [[], "", 0, False, None])
def test_overlay_briefs_reject_non_object_shapes_including_falsy_values(briefs):
    with pytest.raises(routing.BriefError, match="must be an object"):
        routing.resolve_briefs(dict(REGISTRY, briefs=briefs))


def test_overlay_briefs_reject_non_string_values():
    with pytest.raises(routing.BriefError, match="must be a string"):
        routing.resolve_briefs(dict(REGISTRY, briefs={"k_mechanic": ["a", "list"]}))


def test_brief_warning_names_the_bad_key_and_the_file_to_fix():
    assert routing.brief_warning(REGISTRY, None) is None
    warning = routing.brief_warning(dict(REGISTRY, briefs={"k_gone": "stale"}), None)
    assert warning.startswith("⚠")  # owner-addressed channel in the hook keys off this
    assert "k_gone" in warning
    assert "_aitna/model-routing.json" in warning


def test_suppressed_rebind_warning_throttles_and_rearms_on_error_change(tmp_path):
    warn_a = "⚠ bad brief A"
    warn_b = "⚠ bad brief B"
    assert routing.suppressed_rebind_warning(warn_a, "opus", "s1", marker_dir=tmp_path) == [warn_a]
    assert routing.suppressed_rebind_warning(warn_a, "opus", "s1", marker_dir=tmp_path) == []
    assert routing.suppressed_rebind_warning(warn_b, "opus", "s1", marker_dir=tmp_path) == [warn_b]
    assert routing.suppressed_rebind_warning(None, "opus", "s1", marker_dir=tmp_path) == []
    assert routing.suppressed_rebind_warning(warn_a, "opus", "s1", marker_dir=tmp_path) == [warn_a]


def test_suppressed_rebind_warning_without_session_id_fails_visible(tmp_path):
    warning = "⚠ bad brief"
    assert routing.suppressed_rebind_warning(warning, "opus", None, marker_dir=tmp_path) == [warning]
    assert routing.suppressed_rebind_warning(warning, "opus", None, marker_dir=tmp_path) == [warning]
    assert list(tmp_path.iterdir()) == []


def test_agent_specs_cover_every_delegable_task_kind():
    delegable = {
        kind for kind, spec in REGISTRY["task_kinds"].items() if spec["tier"] in ("worker", "reasoner", "auditor")
    }
    covered = {kind for spec in routing.agent_specs() for kind in spec.kinds}
    assert covered == delegable


# --------------------------------------------------------------------------------------
# role_task_kinds
# --------------------------------------------------------------------------------------


def test_role_task_kinds_reference_only_known_task_kinds():
    known = set(REGISTRY["task_kinds"])
    for role, kinds in REGISTRY["role_task_kinds"].items():
        for kind in kinds:
            assert kind in known, f"role_task_kinds[{role!r}] references unknown kind {kind!r}"


def test_role_task_kinds_review_never_routes_edit_kinds():
    edit_kinds = {"mech-edit", "implement-under-spec", "test-scaffold", "validate-loop"}
    review_kinds = set(REGISTRY["role_task_kinds"]["review"])
    assert not (review_kinds & edit_kinds)


def test_role_task_kinds_engineer_never_routes_design_fork():
    assert "design-fork" not in REGISTRY["role_task_kinds"]["engineer"]


# --------------------------------------------------------------------------------------
# local config + staleness + status lines
# --------------------------------------------------------------------------------------


def _fresh_config() -> dict:
    binding = routing.compute_binding(REGISTRY, "large", available=["small", "medium", "large"])
    return routing.local_config(binding, REGISTRY, second_opinion=True, available=["small", "medium", "large"])


def test_staleness_fresh_config_is_none():
    assert routing.staleness(_fresh_config(), REGISTRY, settings_model=None) is None
    assert routing.staleness(_fresh_config(), REGISTRY, settings_model="large") is None


def test_staleness_missing_config():
    assert "not initialized" in routing.staleness({}, REGISTRY, None)


def test_staleness_on_registry_change():
    changed = dict(REGISTRY, briefs={"k_explorer": "new"})
    assert "changed since init" in routing.staleness(_fresh_config(), changed, None)


def test_staleness_on_settings_model_mismatch():
    assert "differs" in routing.staleness(_fresh_config(), REGISTRY, settings_model="medium")


@pytest.fixture
def carriers_present(monkeypatch):
    """Presence is a host fact the test supplies; the status line walks the chain, never the host's `PATH`."""
    monkeypatch.setattr(routing, "carrier_present", lambda registry, provider, project_root: True)


def test_status_lines_name_binding_and_self_check(carriers_present):
    lines = routing.status_lines(_fresh_config(), REGISTRY, "_aitna/akmon", None)
    joined = "\n".join(lines)
    assert "orchestrator=large" in joined
    assert "auditor=large" in joined
    assert "worker=small" in joined
    assert "Self-check" in joined
    assert "⚠" not in joined


def test_status_lines_name_the_chain_head_its_model_and_its_priors(carriers_present):
    """The head is the walk's answer for the session's own carrier, not a stored provider."""
    joined = "\n".join(routing.status_lines(_fresh_config(), REGISTRY, "_aitna/akmon", None))
    assert "second-opinion=codex:sol priors=gpt (on)" in joined


def test_status_lines_follow_a_recorded_session_not_the_vendor(carriers_present):
    config = dict(_fresh_config(), session={"provider": "codex", "model": "sol"})
    joined = "\n".join(routing.status_lines(config, REGISTRY, "_aitna/akmon", None))
    assert "second-opinion=claude:opus priors=claude (on)" in joined


def test_status_lines_warn_when_orchestrator_leaves_corridor():
    ladder = ["haiku", "sonnet", "opus", "fable"]
    binding = routing.compute_binding(REGISTRY, "sonnet", available=ladder)
    config = routing.local_config(binding, REGISTRY, second_opinion=False, available=ladder)
    joined = "\n".join(routing.status_lines(config, REGISTRY, "_aitna/akmon", None))
    assert "⚠" in joined and "below the orchestration floor" in joined


def _one_provider_config(*, second_opinion: bool) -> tuple[dict, dict]:
    """A registry whose ladder holds only the session's own carrier, so the chain is empty."""
    registry = json.loads(json.dumps(REGISTRY))
    registry["second_opinion_policy"]["ladder"] = ["claude"]
    binding = routing.compute_binding(registry, "opus", available=["haiku", "sonnet", "opus"])
    config = routing.local_config(
        binding, registry, second_opinion=second_opinion, available=["haiku", "sonnet", "opus"]
    )
    return registry, config


def test_status_lines_do_not_promise_a_second_opinion_the_chain_cannot_reach(carriers_present):
    """A display that names a provider while every gate runs only the last resort would be a second owner."""
    registry, config = _one_provider_config(second_opinion=True)
    joined = "\n".join(routing.status_lines(config, registry, "_aitna/akmon", None))
    assert "second-opinion=unavailable (on)" in joined
    assert "provider chain is empty" in joined
    assert "⚠" in joined


def test_an_empty_chain_is_not_warned_about_while_second_opinion_is_off(carriers_present):
    """Nothing is lost when the owner never asked for the gate, so it stays quiet."""
    registry, config = _one_provider_config(second_opinion=False)
    joined = "\n".join(routing.status_lines(config, registry, "_aitna/akmon", None))
    assert "second-opinion=unavailable (off)" in joined
    assert "provider chain is empty" not in joined


def test_a_session_of_unknown_priors_reads_priors_unknown_and_names_the_key(carriers_present):
    config = dict(_fresh_config(), session={"provider": "opencode", "model": "x/y"})
    joined = "\n".join(routing.status_lines(config, REGISTRY, "_aitna/akmon", None))
    assert "second-opinion=unavailable priors=unknown (on)" in joined
    assert "providers.opencode.model_families.x/y" in joined


def test_a_retired_key_overlay_refuses_the_status_block_rather_than_degrading_it():
    """The hard failure reaches the status line: no partial status renders beside a stale key."""
    registry = json.loads(json.dumps(REGISTRY))
    registry["openai"]["second_opinion"] = {"report_dir": "x"}
    with pytest.raises(routing.RetiredKeyError, match=r"openai\.second_opinion"):
        routing.status_lines(_fresh_config(), registry, "_aitna/akmon", None)


def test_a_retired_local_config_key_refuses_the_status_block():
    config = dict(_fresh_config(), second_opinion_provider="openai")
    with pytest.raises(routing.RetiredKeyError, match="second_opinion_provider"):
        routing.status_lines(config, REGISTRY, "_aitna/akmon", None)


# --------------------------------------------------------------------------------------
# local_config: auditor, task_kind_floors, second-opinion fallback model
# --------------------------------------------------------------------------------------


def test_local_config_carries_auditor_and_task_kind_floors():
    config = _fresh_config()
    assert config["binding"]["auditor"] == "large"
    assert config["task_kind_floors"] == {}  # no `opus` on the abstract ladder: no corridor floor
    ladder = ["haiku", "sonnet", "opus", "fable"]
    binding = routing.compute_binding(REGISTRY, "opus", available=ladder)
    real = routing.local_config(binding, REGISTRY, second_opinion=False, available=ladder)
    assert real["task_kind_floors"] == {"quant-derivation": "opus"}


def test_local_config_no_task_kind_floors_without_a_ladder():
    binding = routing.compute_binding(SEMANTIC_REGISTRY, "large")
    config = routing.local_config(binding, SEMANTIC_REGISTRY, second_opinion=False, available=None)
    assert config["available"] is None
    assert config["task_kind_floors"] == {}


def test_local_config_records_the_resolved_ladder_and_the_auditor_opt_in():
    binding = routing.compute_binding(REGISTRY, "opus", None, "anthropic", "fable")
    config = routing.local_config(binding, REGISTRY, second_opinion=False, available=None)
    assert config["available"] == LADDER
    assert config["auditor_opt_in"] == "fable"
    assert config["binding"]["auditor"] == "fable"
    assert config["task_kind_floors"] == {"quant-derivation": "opus"}
    # An auditor-only alias in a given list is not part of the recorded ladder.
    listed = routing.local_config(binding, REGISTRY, second_opinion=False, available=AVAILABLE)
    assert listed["available"] == LADDER


def test_local_config_writes_none_of_the_retired_keys_and_no_session_unless_given():
    config = _fresh_config()
    assert "second_opinion_provider" not in config and "second_opinion_fallback_model" not in config
    assert "session" not in config


def test_local_config_records_the_session_stanza_when_given():
    binding = routing.compute_binding(REGISTRY, "large", available=["small", "medium", "large"])
    config = routing.local_config(
        binding, REGISTRY, second_opinion=True, available=None, session={"provider": "qwen", "model": "qwen3-max"}
    )
    assert config["session"] == {"provider": "qwen", "model": "qwen3-max"}


def test_a_rebind_keeps_the_recorded_session_stanza(tmp_path):
    root = _make_project(tmp_path)
    binding = routing.compute_binding(REGISTRY, "large", available=["small", "medium", "large"])
    config = routing.local_config(
        binding, REGISTRY, second_opinion=True, available=["small", "medium", "large"], session={"provider": "qwen"}
    )
    routing.rebind_to(root, REGISTRY, config, "medium")
    rewritten = json.loads((root / routing.local_config_rel()).read_text(encoding="utf-8"))
    assert rewritten["orchestrator"] == "medium"
    assert rewritten["session"] == {"provider": "qwen"}


# --------------------------------------------------------------------------------------
# delegation log
# --------------------------------------------------------------------------------------


def test_delegation_log_line_for_subagent_tools():
    line = routing.delegation_log_line(
        "Agent",
        {"subagent_type": "k_explorer", "model": "small", "description": "find  X"},
        "T0",
        "sess-1",
    )
    # timestamp · session_id · subagent · model · zone · description
    assert line == "T0\tsess-1\tk_explorer\tsmall\t-\tfind X"
    assert routing.delegation_log_line("Task", {}, "T0") == "T0\t-\t-\t-\t-\t"


def test_delegation_log_line_parses_zone_marker():
    line = routing.delegation_log_line(
        "Agent",
        {"subagent_type": "k_explorer", "model": "small", "description": "[zone:auth]  check tokens"},
        "T0",
        "sess-1",
    )
    assert line == "T0\tsess-1\tk_explorer\tsmall\tauth\tcheck tokens"


def test_parse_zone():
    assert routing.parse_zone("[zone:auth] check tokens") == ("auth", "check tokens")
    assert routing.parse_zone("no marker here") == (None, "no marker here")
    assert routing.parse_zone("[zone:] empty") == (None, "empty")


def test_parse_delegation_entries_current_and_legacy():
    entries = routing.parse_delegation_entries(
        [
            "T0\tsess-1\tk_explorer\tsmall\tauth\tcheck tokens",
            "T1\tk_explorer\tsmall\tlegacy line",  # legacy 4-col: no session/zone
            "too\tshort",  # skipped
            "",  # skipped
        ]
    )
    assert len(entries) == 2
    assert entries[0] == routing.DelegationEntry("T0", "sess-1", "k_explorer", "small", "auth", "check tokens")
    assert entries[1] == routing.DelegationEntry("T1", None, "k_explorer", "small", None, "legacy line")


def test_delegation_log_ignores_other_tools():
    assert routing.delegation_log_line("Bash", {"command": "ls"}, "T0") is None


# --------------------------------------------------------------------------------------
# Bound-model derivation (console line / record name the agent's pinned model)
# --------------------------------------------------------------------------------------

_BINDING_CONFIG = {
    "binding": {"worker": "haiku", "mid": "sonnet", "reasoner": "opus", "auditor": "fable"},
    "available": ["haiku", "sonnet", "opus", "fable"],
}


def test_bound_model_for_derives_from_binding_by_tier():
    assert routing.bound_model_for(_BINDING_CONFIG, "k_explorer") == "haiku"  # worker
    assert routing.bound_model_for(_BINDING_CONFIG, "k_implementer") == "sonnet"  # mid
    assert routing.bound_model_for(_BINDING_CONFIG, "k_reasoner") == "opus"  # reasoner
    assert routing.bound_model_for(_BINDING_CONFIG, "k_auditor") == "fable"  # auditor
    assert routing.bound_model_for(_BINDING_CONFIG, "general-purpose") is None  # host built-in
    assert routing.bound_model_for({}, "k_explorer") is None  # no binding


def test_bound_model_for_skips_semantic_fallback_token():
    """No recorded ladder is semantic fallback: report no pin, not the label.

    Built from ``local_config`` rather than by hand — the previous fixture paired semantic
    tier labels with a non-empty ``available``, a state neither ``compute_binding`` nor
    ``local_config`` can produce, so it passed while the reachable one reported ``worker``
    and ``strongest`` as if they were models.
    """
    registry = SEMANTIC_REGISTRY
    binding = routing.compute_binding(registry, "opus", None, "anthropic")
    assert binding.semantic_fallback is True
    config = routing.local_config(registry=registry, binding=binding, second_opinion=False, available=None)
    assert config["available"] is None
    assert config["binding"]["worker"] == "worker"  # a label, not a vendor alias
    for agent in ("k_explorer", "k_mechanic", "k_implementer", "k_reasoner", "k_auditor"):
        assert routing.bound_model_for(config, agent) is None
    # The mirror it claims: the generated agent file carries no `model:` line in this mode.
    content = routing.agent_file_content(routing._agent_by_name()["k_reasoner"], binding)
    assert not any(line.startswith("model:") for line in content.splitlines())
    # A binding value outside a recorded ladder (hand-edited config) is still refused.
    stale = {"binding": {"worker": "retired"}, "available": ["haiku", "sonnet"]}
    assert routing.bound_model_for(stale, "k_explorer") is None


@pytest.mark.parametrize(
    "available",
    ["haiku", {"haiku": True}, ["haiku", 7], 42],
)
def test_bound_model_for_rejects_malformed_available_ladder(available):
    """Hand-edited config cannot turn malformed discovery data into a claimed pin."""
    config = {"binding": {"worker": "haiku"}, "available": available}
    assert routing.bound_model_for(config, "k_explorer") is None


def test_delegation_log_line_uses_bound_model_and_call_override():
    line = routing.delegation_log_line("Agent", {"subagent_type": "k_explorer", "description": "d"}, "T0", "s", "haiku")
    assert line == "T0\ts\tk_explorer\thaiku\t-\td"
    # An explicit model on the call overrides the bound one.
    override = routing.delegation_log_line(
        "Agent", {"subagent_type": "k_explorer", "model": "opus", "description": "d"}, "T0", "s", "haiku"
    )
    assert override == "T0\ts\tk_explorer\topus\t-\td"


# --------------------------------------------------------------------------------------
# C20 — role → task-kind advisory
# --------------------------------------------------------------------------------------


def test_subagent_kinds():
    assert routing.subagent_kinds("k_explorer") == ("explore-search", "summarize")
    assert routing.subagent_kinds("general-purpose") == ()


def test_role_matrix_warning_d2_4_base_predicate_and_boundaries():
    registry = routing.load_registry(_AKMON)
    base_registry = {**registry, "cross_cutting_kinds": []}
    # Edit agents under the analysis-only review role -> warn (no kind intersects).
    assert routing.role_matrix_warning(base_registry, "k_mechanic", "review") is not None
    assert routing.role_matrix_warning(base_registry, "k_implementer", "review") is not None
    # Accepted agent-granularity boundary: one allowed overlap suppresses the advisory even
    # when the same multi-kind agent also carries a kind forbidden to that role.
    assert routing.role_matrix_warning(base_registry, "k_reasoner", "review") is None
    assert routing.role_matrix_warning(base_registry, "k_mechanic", "architect") is None
    assert routing.role_matrix_warning(base_registry, "k_reasoner", "engineer") is None
    # engineer may route implementation.
    assert routing.role_matrix_warning(base_registry, "k_implementer", "engineer") is None
    # No/unknown role, or a host built-in with no kinds -> no check.
    assert routing.role_matrix_warning(base_registry, "k_mechanic", None) is None
    assert routing.role_matrix_warning(base_registry, "k_mechanic", "no-such-role") is None
    assert routing.role_matrix_warning(base_registry, "general-purpose", "review") is None


def test_role_matrix_warning_renders_effective_allowed_in_registry_order():
    registry = routing.load_registry(_AKMON)
    base_registry = {**registry, "cross_cutting_kinds": []}
    assert routing.role_matrix_warning(base_registry, "k_mechanic", "review") == (
        "role/task-kind: k_mechanic (mech-edit, test-scaffold, doc-sync) is outside the active "
        "role 'review' — it routes explore-search, summarize, debug-deep, plan-draft."
    )


def test_role_matrix_directive_shares_the_warning_predicate():
    """ADR 0006 item 4: the model's copy says re-route or switch role, silent with the owner's (M209)."""
    base_registry = {**routing.load_registry(_AKMON), "cross_cutting_kinds": []}
    directive = routing.role_matrix_directive(base_registry, "k_mechanic", "review")
    assert directive is not None and "re-route this work" in directive and "role switch" in directive
    for agent, role in [("k_reasoner", "review"), ("k_mechanic", None), ("general-purpose", "review")]:
        assert routing.role_matrix_directive(base_registry, agent, role) is None
        assert routing.role_matrix_warning(base_registry, agent, role) is None


def test_role_matrix_warning_d2_6_cross_cutting_extension():
    registry = routing.load_registry(_AKMON)
    # Cross-cutting verification (A7 (b)): k_auditor's only kind is audit, a
    # cross_cutting_kind -> routable from ANY role, never warns (incl. roles whose row omits it).
    for role in ("review", "architect", "engineer", "learn", "release"):
        assert routing.role_matrix_warning(registry, "k_auditor", role) is None
    # The exemption is driven by cross_cutting_kinds, not the per-role rows: drop it and the
    # same routing warns again (guards against the kind silently re-entering a row instead).
    gated = {**registry, "cross_cutting_kinds": []}
    assert routing.role_matrix_warning(gated, "k_auditor", "engineer") is not None


def _assistant_turn(text, *, sidechain=False):
    entry = {"type": "assistant", "message": {"content": text}}
    if sidechain:
        entry["isSidechain"] = True
    return json.dumps(entry)  # default ensure_ascii=True -> emoji is \u-escaped, as a real transcript may be


def test_active_role_reads_last_main_chain_declaration(tmp_path):
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_text(
        _assistant_turn([{"type": "text", "text": "🧭 role: review — analysis"}])
        + "\n"
        + _assistant_turn("🧭 role: engineer — build it")
        + "\n",
        encoding="utf-8",
    )
    assert routing.active_role(transcript) == "engineer"  # last declaration wins
    assert routing.active_role(tmp_path / "missing.jsonl") is None
    assert routing.active_role(None) is None


def test_active_role_requires_first_content_and_ignores_quoted_examples(tmp_path):
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_text(
        _assistant_turn("  \n🧭 role: review — analysis\nLater: `🧭 role: engineer — example`")
        + "\n"
        + _assistant_turn("Quoted: `🧭 role: engineer — code/tests`")
        + "\n"
        + _assistant_turn("- **Format:** put `🧭 role: engineer — code/tests` on the first non-blank line")
        + "\n"
        + _assistant_turn("```text\n🧭 role: architect — example\n```")
        + "\n"
        + _assistant_turn("> 🧭 role: engineer — quoted")
        + "\n",
        encoding="utf-8",
    )
    assert routing.active_role(transcript) == "review"


def test_active_role_accepts_the_agent_alias_for_one_release(tmp_path):
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_text(_assistant_turn("🧭 agent: Review — alias") + "\n", encoding="utf-8")
    assert routing.active_role(transcript) == "review"
    transcript.write_text(
        _assistant_turn("🧭 role: engineer — new") + "\n" + _assistant_turn("🧭 agent: architect — alias") + "\n",
        encoding="utf-8",
    )
    assert routing.active_role(transcript) == "architect"  # last declaration wins, either spelling


def test_active_role_case_normalizes_the_role_name(tmp_path):
    transcript = tmp_path / "transcript.jsonl"
    transcript.write_text(_assistant_turn("🧭 role: Engineer — build") + "\n", encoding="utf-8")
    role = routing.active_role(transcript)
    assert role == "engineer"
    restricted = {"role_task_kinds": {"engineer": ["explore-search"]}, "cross_cutting_kinds": []}
    assert routing.role_matrix_warning(restricted, "k_mechanic", role) is not None


def test_role_matrix_warning_warns_for_a_known_empty_role_row():
    registry = {"role_task_kinds": {"review": []}, "cross_cutting_kinds": []}
    warning = routing.role_matrix_warning(registry, "k_mechanic", "review")
    assert warning is not None
    assert "'review' — it routes no task kinds." in warning


def test_active_role_ignores_sidechain_turns(tmp_path):
    transcript = tmp_path / "t.jsonl"
    transcript.write_text(_assistant_turn("🧭 role: review", sidechain=True) + "\n", encoding="utf-8")
    assert routing.active_role(transcript) is None


# --------------------------------------------------------------------------------------
# init tool (end to end on a throwaway tree)
# --------------------------------------------------------------------------------------


def test_init_writes_agents_and_config_and_is_idempotent(tmp_path, capsys):
    root = _make_project(tmp_path)
    init = _load_init()

    assert (
        init.main(
            [
                "--project-root",
                str(root),
                "--orchestrator",
                "large",
                "--available",
                "small,medium,large",
                "--second-opinion",
                "on",
            ]
        )
        == 0
    )
    config = json.loads((root / ".claude" / "model-routing.local.json").read_text(encoding="utf-8"))
    assert config["orchestrator"] == "large"
    assert config["binding"]["worker"] == "small"
    assert config["second_opinion"] is True
    assert config["registry_hash"] == routing.registry_hash(routing.load_registry(root / "_aitna" / "akmon", root))
    assert (root / ".claude" / "agents" / "k_reasoner.md").is_file()
    auditor_file = root / ".claude" / "agents" / "k_auditor.md"
    assert auditor_file.is_file()
    auditor_content = auditor_file.read_text(encoding="utf-8")
    assert "model: large" in auditor_content
    assert "tools: Read, Grep, Glob, Bash" in auditor_content

    capsys.readouterr()
    # Second run: everything already matches; --check agrees.
    assert (
        init.main(
            [
                "--project-root",
                str(root),
                "--orchestrator",
                "large",
                "--available",
                "small,medium,large",
                "--second-opinion",
                "on",
            ]
        )
        == 0
    )
    assert "updated:" not in capsys.readouterr().out
    assert (
        init.main(
            [
                "--project-root",
                str(root),
                "--orchestrator",
                "large",
                "--available",
                "small,medium,large",
                "--second-opinion",
                "on",
                "--check",
            ]
        )
        == 0
    )


def test_init_check_flags_stale_agents(tmp_path, capsys):
    root = _make_project(tmp_path)
    init = _load_init()
    assert init.main(["--project-root", str(root), "--orchestrator", "large", "--available", "small,medium,large"]) == 0
    (root / ".claude" / "agents" / "k_explorer.md").write_text("hand-edited\n", encoding="utf-8")
    assert (
        init.main(
            ["--project-root", str(root), "--orchestrator", "large", "--available", "small,medium,large", "--check"]
        )
        == 1
    )


def test_init_migrates_legacy_brief_key_and_prunes_old_generated_agent(tmp_path):
    root = _make_project(tmp_path)
    routing.overlay_path(root).write_text(
        json.dumps({"briefs": {"k-mechanic": "Run every project command with `uv run`."}}),
        encoding="utf-8",
    )
    old = root / routing.agents_dir_rel() / "k-mechanic.md"
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_text(f"old brief\n{routing.generated_banner()}\n", encoding="utf-8")

    assert (
        _load_init().main(["--project-root", str(root), "--orchestrator", "large", "--available", "small,medium,large"])
        == 0
    )

    generated = root / routing.agents_dir_rel() / "k_mechanic.md"
    assert "Run every project command with `uv run`." in generated.read_text(encoding="utf-8")
    assert not old.exists()


def test_init_preserves_second_opinion_when_flag_omitted(tmp_path):
    root = _make_project(tmp_path)
    init = _load_init()
    assert (
        init.main(
            [
                "--project-root",
                str(root),
                "--orchestrator",
                "large",
                "--available",
                "small,medium,large",
                "--second-opinion",
                "on",
            ]
        )
        == 0
    )
    assert init.main(["--project-root", str(root), "--orchestrator", "large", "--available", "small,medium,large"]) == 0
    config = json.loads((root / ".claude" / "model-routing.local.json").read_text(encoding="utf-8"))
    assert config["second_opinion"] is True


def _init_config(root: Path) -> dict:
    return json.loads((root / ".claude" / "model-routing.local.json").read_text(encoding="utf-8"))


def test_init_summary_prints_the_resolved_chain_head_not_a_stored_harness(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(routing, "carrier_present", lambda registry, provider, project_root: True)
    root = _make_project(tmp_path)

    assert _load_init().main(["--project-root", str(root), "--orchestrator", "opus", "--second-opinion", "on"]) == 0

    assert "second-opinion=codex:sol priors=gpt (on)" in capsys.readouterr().out
    assert "second_opinion_provider" not in _init_config(root)


def test_init_records_the_session_stanza_without_binding_a_harness(tmp_path, monkeypatch):
    monkeypatch.setattr(routing, "carrier_present", lambda registry, provider, project_root: True)
    root = _make_project(tmp_path)
    init = _load_init()
    argv = ["--project-root", str(root), "--orchestrator", "opus", "--session-provider", "qwen", "--session-model", "q"]

    assert init.main(argv) == 0

    assert _init_config(root)["session"] == {"provider": "qwen", "model": "q"}
    # Re-running without the flags keeps what was recorded.
    assert init.main(["--project-root", str(root), "--orchestrator", "opus"]) == 0
    assert _init_config(root)["session"] == {"provider": "qwen", "model": "q"}


def test_init_session_model_alone_borrows_the_vendors_carrier(tmp_path):
    root = _make_project(tmp_path)

    assert _load_init().main(["--project-root", str(root), "--orchestrator", "opus", "--session-model", "sonnet"]) == 0

    assert _init_config(root)["session"] == {"provider": "claude", "model": "sonnet"}


def _init_main(root: Path, *flags: str) -> int:
    return _load_init().main(["--project-root", str(root), "--orchestrator", "opus", *flags])


def test_init_records_the_session_family_and_resolve_session_reads_it(tmp_path, monkeypatch):
    monkeypatch.setattr(routing, "carrier_present", lambda registry, provider, project_root: True)
    root = _make_project(tmp_path)

    assert _init_main(root, "--session-provider", "opencode", "--session-model", "x/y", "--session-family", "qwen") == 0

    config = _init_config(root)
    assert config["session"] == {"provider": "opencode", "model": "x/y", "family": "qwen"}
    registry = routing.load_registry(root / "_aitna" / "akmon", root)
    # opencode ships with no family, so the answer can only have come from the recorded stanza.
    assert routing.resolve_session(registry, config).family == "qwen"


def test_init_session_family_alone_keeps_the_recorded_provider_and_model(tmp_path):
    root = _make_project(tmp_path)
    assert _init_main(root, "--session-provider", "qwen", "--session-model", "q") == 0

    assert _init_main(root, "--session-family", "gemini") == 0

    assert _init_config(root)["session"] == {"provider": "qwen", "model": "q", "family": "gemini"}


def test_init_a_new_session_model_drops_the_family_recorded_for_the_old_one(tmp_path):
    """The family belongs to the model (D15): a recorded one never silently rides along to another model."""
    root = _make_project(tmp_path)
    assert _init_main(root, "--session-provider", "opencode", "--session-model", "a", "--session-family", "qwen") == 0

    assert _init_main(root, "--session-model", "b") == 0

    assert _init_config(root)["session"] == {"provider": "opencode", "model": "b"}


def test_init_rerun_without_flags_keeps_the_recorded_family(tmp_path):
    root = _make_project(tmp_path)
    assert _init_main(root, "--session-provider", "opencode", "--session-model", "a", "--session-family", "qwen") == 0

    assert _init_main(root) == 0

    assert _init_config(root)["session"] == {"provider": "opencode", "model": "a", "family": "qwen"}


def test_init_refuses_a_family_outside_the_vocabulary_naming_the_overlay_to_extend(tmp_path, capsys):
    root = _make_project(tmp_path)

    assert _init_main(root, "--session-provider", "opencode", "--session-family", "deepseek") == 2

    err = capsys.readouterr().err
    assert err.startswith(
        "error: --session-family 'deepseek' is not in the family vocabulary (claude, gpt, qwen, gemini)"
    )
    assert "second_opinion_policy.families.deepseek in _aitna/.local/model-routing.json" in err
    assert "_aitna/model-routing.json to share it with the team" in err
    assert not (root / ".claude" / "model-routing.local.json").exists()


def test_init_accepts_a_family_an_overlay_added_to_the_vocabulary(tmp_path):
    root = _make_project(tmp_path)
    _write_local_overlay(root, {"second_opinion_policy": {"families": {"deepseek": "DeepSeek models"}}})

    assert _init_main(root, "--session-provider", "opencode", "--session-family", "deepseek") == 0

    assert _init_config(root)["session"] == {"provider": "opencode", "family": "deepseek"}


def test_init_vendor_naming_a_carrier_points_at_session_provider(tmp_path, capsys):
    root = _make_project(tmp_path)

    with pytest.raises(SystemExit) as raised:
        _load_init().main(["--project-root", str(root), "--vendor", "qwen"])

    assert raised.value.code == 2
    err = capsys.readouterr().err
    assert "--vendor 'qwen' names a carrier" in err
    assert "--session-provider qwen" in err
    assert "--vendor must be one of: anthropic, openai" in err


def test_init_vendor_naming_nothing_keeps_the_plain_refusal(tmp_path, capsys):
    root = _make_project(tmp_path)

    with pytest.raises(SystemExit):
        _load_init().main(["--project-root", str(root), "--vendor", "ghost"])

    err = capsys.readouterr().err
    assert "--vendor must be one of: anthropic, openai" in err
    assert "names a carrier" not in err


def test_init_refuses_an_overlay_carrying_a_retired_key_and_writes_nothing(tmp_path, capsys):
    root = _make_project(tmp_path)
    overlay = root / "_aitna" / "model-routing.json"
    overlay.parent.mkdir(parents=True, exist_ok=True)
    overlay.write_text(json.dumps({"second_opinion_policy": {"diversity_ladder": []}}), encoding="utf-8")

    assert _load_init().main(["--project-root", str(root), "--orchestrator", "opus"]) == 2

    assert "second_opinion_policy.diversity_ladder" in capsys.readouterr().err
    assert not (root / ".claude" / "model-routing.local.json").exists()


# --------------------------------------------------------------------------------------
# orchestrator detection from the transcript + rebind
# --------------------------------------------------------------------------------------

AVAILABLE = ["haiku", "sonnet", "opus", "fable"]
LADDER = ["haiku", "sonnet", "opus"]  # the shipped anthropic harness ladder: fable is auditor-only


def test_resolve_alias_matches_substring_and_prefers_longest():
    assert routing.resolve_alias("claude-opus-4-8", AVAILABLE) == "opus"
    assert routing.resolve_alias("claude-fable-5", AVAILABLE) == "fable"
    assert routing.resolve_alias("claude-haiku-4-5-20251001", AVAILABLE) == "haiku"


def test_resolve_alias_none_for_unknown_or_missing():
    assert routing.resolve_alias("gpt-5", AVAILABLE) is None
    assert routing.resolve_alias("claude-opus-4-8", None) is None
    assert routing.resolve_alias(None, AVAILABLE) is None


def _write_transcript(path: Path, entries: list[dict]) -> None:
    path.write_text("".join(json.dumps(entry) + "\n" for entry in entries), encoding="utf-8")


def _assistant(model: str, *, sidechain: bool = False, usage: dict | None = None) -> dict:
    message: dict = {"model": model}
    if usage is not None:
        message["usage"] = usage
    return {"type": "assistant", "isSidechain": sidechain, "message": message}


def test_detect_orchestrator_returns_last_main_chain_model(tmp_path):
    transcript = tmp_path / "t.jsonl"
    _write_transcript(
        transcript,
        [
            {"type": "user", "message": {"role": "user"}},
            _assistant("claude-fable-5"),
            _assistant("claude-haiku-4-5", sidechain=True),  # a delegate — must be skipped
            _assistant("claude-opus-4-8"),
        ],
    )
    assert routing.detect_orchestrator(transcript, AVAILABLE) == "opus"


def test_detect_orchestrator_skips_sidechain_only_and_synthetic(tmp_path):
    transcript = tmp_path / "t.jsonl"
    _write_transcript(
        transcript,
        [
            _assistant("claude-fable-5"),
            _assistant("claude-haiku-4-5", sidechain=True),
            {"type": "assistant", "isSidechain": False, "message": {"model": "<synthetic>"}},
        ],
    )
    assert routing.detect_orchestrator(transcript, AVAILABLE) == "fable"


def test_detect_orchestrator_none_when_missing_empty_or_malformed(tmp_path):
    assert routing.detect_orchestrator(None, AVAILABLE) is None
    assert routing.detect_orchestrator(tmp_path / "nope.jsonl", AVAILABLE) is None
    empty = tmp_path / "empty.jsonl"
    empty.write_text("", encoding="utf-8")
    assert routing.detect_orchestrator(empty, AVAILABLE) is None
    junk = tmp_path / "junk.jsonl"
    junk.write_text('not json but has "model" text\n', encoding="utf-8")
    assert routing.detect_orchestrator(junk, AVAILABLE) is None


def test_rebind_to_recomputes_binding_and_regenerates_artifacts(tmp_path):
    root = _make_project(tmp_path)
    init = _load_init()
    assert init.main(["--project-root", str(root), "--orchestrator", "sonnet", "--available", ",".join(LADDER)]) == 0
    registry = routing.load_registry(root / "_aitna" / "akmon", root)
    config = json.loads((root / routing.local_config_rel()).read_text(encoding="utf-8"))
    assert config["binding"]["reasoner"] == "sonnet"

    binding, changed = routing.rebind_to(root, registry, config, "opus")
    assert binding.reasoner == "opus"  # dynamic reasoner follows the new orchestrator
    assert binding.auditor == "opus"  # pinned max, unchanged
    assert changed  # files were rewritten
    new_config = json.loads((root / routing.local_config_rel()).read_text(encoding="utf-8"))
    assert new_config["orchestrator"] == "opus"
    assert "model: opus" in (root / ".claude" / "agents" / "k_reasoner.md").read_text(encoding="utf-8")

    # Idempotent: rebinding to the same orchestrator rewrites nothing.
    _, changed_again = routing.rebind_to(root, registry, new_config, "opus")
    assert changed_again == []


def test_rebind_prunes_renamed_generated_agents_but_keeps_hand_written_ones(tmp_path):
    root = _make_project(tmp_path)
    init = _load_init()
    assert init.main(["--project-root", str(root), "--orchestrator", "opus", "--available", ",".join(AVAILABLE)]) == 0
    agents = root / routing.agents_dir_rel()

    # A definition left behind by a previous agent name (carries the generated banner) …
    stale = agents / "k-oldname.md"
    stale.write_text(f"---\nname: k-oldname\n---\n\n{routing.generated_banner()}\n", encoding="utf-8")
    # … and one the project wrote by hand, which must survive untouched.
    handwritten = agents / "my-own-agent.md"
    handwritten.write_text("---\nname: my-own-agent\n---\n\nmine, not generated\n", encoding="utf-8")

    registry = routing.load_registry(root / "_aitna" / "akmon", root)
    config = json.loads((root / routing.local_config_rel()).read_text(encoding="utf-8"))
    routing.rebind_to(root, registry, config, "fable")

    assert not stale.exists()
    assert handwritten.read_text(encoding="utf-8") == "---\nname: my-own-agent\n---\n\nmine, not generated\n"
    assert (agents / "k_explorer.md").is_file()  # a planned agent is never a deletion target


def test_obsolete_agent_files_reports_without_deleting_in_dry_run(tmp_path):
    root = _make_project(tmp_path)
    init = _load_init()
    assert init.main(["--project-root", str(root), "--orchestrator", "opus", "--available", ",".join(AVAILABLE)]) == 0
    stale = root / routing.agents_dir_rel() / "k-gone.md"
    stale.write_text(f"{routing.generated_banner()}\n", encoding="utf-8")

    planned = [
        root / rel
        for rel in routing.generated_agent_files(
            routing.load_registry(root / "_aitna" / "akmon", root),
            routing.compute_binding(
                routing.load_registry(root / "_aitna" / "akmon", root), "opus", AVAILABLE, "anthropic"
            ),
        )
    ]
    assert routing.remove_obsolete_agents(root, planned, write=False) == [stale]
    assert stale.exists()  # dry-run reports the deletion it would make, and makes none


def test_obsolete_agent_files_empty_when_agents_dir_missing(tmp_path):
    assert routing.obsolete_agent_files(tmp_path, []) == []


def test_rebind_notice_names_binding_and_warns_when_weak():
    config = {
        "orchestrator": "haiku",
        "vendor": "anthropic",
        "available": AVAILABLE,
        "binding": {"reasoner": "haiku", "auditor": "fable", "worker": "haiku", "mid": "sonnet"},
    }
    lines = routing.rebind_notice(config, REGISTRY)
    assert "orchestrator model changed → haiku" in lines[0]
    assert "auditor=fable" in lines[0]
    assert any("⚠" in line for line in lines)  # haiku is below the orchestration floor → corridor warning


# --------------------------------------------------------------------------------------
# hook entry — event branching (SessionStart vs UserPromptSubmit) + rebind
# --------------------------------------------------------------------------------------


def _load_hook():
    spec = importlib.util.spec_from_file_location("model_routing_hook", _AKMON / "hooks" / "model-routing.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _init_project(tmp_path: Path, orchestrator: str = "fable") -> Path:
    root = _make_project(tmp_path)
    assert (
        _load_init().main(
            ["--project-root", str(root), "--orchestrator", orchestrator, "--available", ",".join(LADDER)]
        )
        == 0
    )
    return root


def test_hook_session_start_status_line_without_transcript(tmp_path):
    root = _init_project(tmp_path)
    result = _load_hook().model_routing_result(root, {"hook_event_name": "SessionStart"})
    assert result.event_name == "SessionStart"
    assert "orchestrator=fable" in result.additional_context


def test_hook_session_start_rebinds_to_detected_model(tmp_path):
    root = _init_project(tmp_path, "fable")
    transcript = tmp_path / "t.jsonl"
    _write_transcript(transcript, [_assistant("claude-opus-4-8")])
    result = _load_hook().model_routing_result(
        root, {"hook_event_name": "SessionStart", "transcript_path": str(transcript)}
    )
    assert "orchestrator=opus" in result.additional_context  # detected + rebound
    config = json.loads((root / routing.local_config_rel()).read_text(encoding="utf-8"))
    assert config["orchestrator"] == "opus"
    assert "model: opus" in (root / ".claude" / "agents" / "k_reasoner.md").read_text(encoding="utf-8")


def test_hook_user_prompt_submit_silent_without_change(tmp_path):
    root = _init_project(tmp_path, "fable")
    transcript = tmp_path / "t.jsonl"
    _write_transcript(transcript, [_assistant("claude-fable-5")])  # same as configured
    result = _load_hook().model_routing_result(
        root, {"hook_event_name": "UserPromptSubmit", "transcript_path": str(transcript)}
    )
    assert result is None  # no change → zero token cost


def test_hook_user_prompt_submit_notice_on_switch(tmp_path):
    root = _init_project(tmp_path, "fable")
    transcript = tmp_path / "t.jsonl"
    _write_transcript(transcript, [_assistant("claude-opus-4-8")])
    result = _load_hook().model_routing_result(
        root, {"hook_event_name": "UserPromptSubmit", "transcript_path": str(transcript)}
    )
    assert result.event_name == "UserPromptSubmit"
    assert "orchestrator model changed → opus" in result.additional_context
    assert "model: opus" in (root / ".claude" / "agents" / "k_reasoner.md").read_text(encoding="utf-8")
    # Owner-addressed → dual-channel (requirement 11): the notice also reaches the UI.
    assert "orchestrator model changed → opus" in result.system_message


def _break_overlay(root: Path) -> None:
    routing.overlay_path(root).write_text(json.dumps({"briefs": {"k_gone": "stale key"}}), encoding="utf-8")


def test_hook_refuses_the_rebind_while_the_overlay_briefs_are_unusable(tmp_path):
    root = _init_project(tmp_path, "sonnet")
    _break_overlay(root)
    transcript = tmp_path / "t.jsonl"
    _write_transcript(transcript, [_assistant("claude-opus-4-8")])

    result = _load_hook().model_routing_result(
        root, {"hook_event_name": "SessionStart", "transcript_path": str(transcript)}
    )

    # Regenerating now would ship the definitions without the overlay's briefs, so nothing
    # is rewritten — and the owner is told why, on the channel they actually see (C50).
    for delivered in (result.additional_context, result.system_message):
        assert "k_gone" in delivered
        assert "_aitna/model-routing.json" in delivered
    assert "model: sonnet" in (root / ".claude" / "agents" / "k_reasoner.md").read_text(encoding="utf-8")
    config = json.loads((root / routing.local_config_rel()).read_text(encoding="utf-8"))
    assert config["orchestrator"] == "sonnet"


def test_hook_user_prompt_submit_reports_the_suppressed_rebind_once_per_episode(tmp_path, monkeypatch):
    root = _init_project(tmp_path, "sonnet")
    marker_dir = tmp_path / "markers"
    marker_dir.mkdir()
    monkeypatch.setattr(routing.tempfile, "gettempdir", lambda: str(marker_dir))
    _break_overlay(root)
    transcript = tmp_path / "t.jsonl"
    _write_transcript(transcript, [_assistant("claude-opus-4-8")])

    result = _load_hook().model_routing_result(
        root,
        {"hook_event_name": "UserPromptSubmit", "transcript_path": str(transcript), "session_id": "session-c50"},
    )

    assert "k_gone" in result.additional_context
    assert "k_gone" in result.system_message  # owner-addressed → dual-channel (requirement 11)
    assert "orchestrator model changed" not in result.additional_context  # no rebind happened to announce
    assert "model: sonnet" in (root / ".claude" / "agents" / "k_reasoner.md").read_text(encoding="utf-8")

    repeated = _load_hook().model_routing_result(
        root,
        {"hook_event_name": "UserPromptSubmit", "transcript_path": str(transcript), "session_id": "session-c50"},
    )
    assert repeated is None

    # A different refused target is a new episode and must be owner-visible again.
    _write_transcript(transcript, [_assistant("claude-haiku-4-5")])
    changed = _load_hook().model_routing_result(
        root,
        {"hook_event_name": "UserPromptSubmit", "transcript_path": str(transcript), "session_id": "session-c50"},
    )
    assert "k_gone" in changed.system_message

    # Clearing the condition resets the episode; the original target then re-arms.
    _write_transcript(transcript, [_assistant("claude-sonnet-4-6")])
    assert (
        _load_hook().model_routing_result(
            root,
            {"hook_event_name": "UserPromptSubmit", "transcript_path": str(transcript), "session_id": "session-c50"},
        )
        is None
    )
    _write_transcript(transcript, [_assistant("claude-opus-4-8")])
    rearmed = _load_hook().model_routing_result(
        root,
        {"hook_event_name": "UserPromptSubmit", "transcript_path": str(transcript), "session_id": "session-c50"},
    )
    assert "k_gone" in rearmed.system_message


def test_hook_user_prompt_submit_stays_silent_on_a_bad_overlay_without_a_switch(tmp_path):
    root = _init_project(tmp_path, "fable")
    _break_overlay(root)
    transcript = tmp_path / "t.jsonl"
    _write_transcript(transcript, [_assistant("claude-fable-5")])  # same model as configured

    # The warning belongs to the moment a regeneration is refused; repeating it every turn
    # would be a per-turn token tax on a condition SessionStart already stated.
    assert (
        _load_hook().model_routing_result(
            root, {"hook_event_name": "UserPromptSubmit", "transcript_path": str(transcript)}
        )
        is None
    )


def test_init_writes_nothing_when_an_overlay_brief_key_matches_no_agent(tmp_path, capsys):
    root = _init_project(tmp_path, "fable")
    reasoner = root / ".claude" / "agents" / "k_reasoner.md"
    before = reasoner.read_text(encoding="utf-8")
    stale = root / routing.agents_dir_rel() / "k-oldname.md"
    stale.write_text(f"{routing.generated_banner()}\n", encoding="utf-8")
    _break_overlay(root)

    argv = ["--project-root", str(root), "--orchestrator", "opus", "--available", ",".join(AVAILABLE)]
    code = _load_init().main(argv)

    assert code == 2
    assert "k_gone" in capsys.readouterr().err
    assert reasoner.read_text(encoding="utf-8") == before  # no partial regeneration …
    assert stale.exists()  # … and no sweep of the files that still carry the old briefs


def test_hook_rebind_migrates_legacy_brief_key_and_prunes_old_generated_agent(tmp_path):
    root = _init_project(tmp_path, "fable")
    routing.overlay_path(root).write_text(
        json.dumps({"briefs": {"k-reasoner": "Use the consumer's load-bearing abstractions."}}),
        encoding="utf-8",
    )
    old = root / routing.agents_dir_rel() / "k-reasoner.md"
    old.write_text(f"old brief\n{routing.generated_banner()}\n", encoding="utf-8")
    transcript = tmp_path / "legacy-rebind.jsonl"
    _write_transcript(transcript, [_assistant("claude-opus-4-8")])

    result = _load_hook().model_routing_result(
        root, {"hook_event_name": "UserPromptSubmit", "transcript_path": str(transcript)}
    )

    assert "orchestrator model changed" in result.additional_context
    generated = root / routing.agents_dir_rel() / "k_reasoner.md"
    text = generated.read_text(encoding="utf-8")
    assert "Use the consumer's load-bearing abstractions." in text
    assert "model: opus" in text
    assert not old.exists()


def test_hook_session_start_owner_sees_corridor_warning(tmp_path):
    # A sonnet orchestrator sits below the opus floor → the corridor warning,
    # surfaced to the owner as systemMessage while the status line stays in context.
    root = _init_project(tmp_path, "sonnet")
    result = _load_hook().model_routing_result(root, {"hook_event_name": "SessionStart"})
    assert "below the orchestration floor (opus)" in result.additional_context
    assert "below the orchestration floor (opus)" in result.system_message
    assert "model routing:" not in (result.system_message or "")  # status line is context-only


def test_hook_session_start_owner_sees_init_instruction(tmp_path):
    root = _make_project(tmp_path)  # no init → stale
    result = _load_hook().model_routing_result(root, {"hook_event_name": "SessionStart"})
    assert "needs initialization" in result.additional_context
    assert "needs initialization" in result.system_message
    assert "model_routing/init --orchestrator" in result.additional_context


def test_recovery_instructions_reach_the_tree_through_the_cli_in_package_mode(tmp_path):
    """The recovery command must work in the tree the project actually has, in a spelling that lasts.

    It used to name `<dev root>/akmon`, which package mode does not have. Naming the
    executing tree literally would be no better: since C77 that tree is inside the wheel, so
    the literal path carries the venv's Python version and breaks on the next bump. `akmon
    tool` is the installed CLI's own command and stays true wherever the venv is (ADR-0020/D06).
    """
    root = _make_package_project(tmp_path)

    result = _load_hook().model_routing_result(root, {"hook_event_name": "SessionStart"})
    assert "`akmon tool model_routing/init --orchestrator" in result.additional_context
    assert "site-packages" not in result.additional_context
    assert "_aitna/akmon/tools" not in result.additional_context
    assert "_aitna/.akmon/tools" not in result.additional_context

    lines = "\n".join(routing.status_lines(_fresh_config(), REGISTRY, "akmon tool model_routing/init", None))
    assert "re-run `akmon tool model_routing/init --orchestrator <alias>`" in lines


def test_tool_command_is_the_mount_script_or_the_installed_cli():
    mounted = routing.tool_command("_aitna/akmon", "model_routing/init")
    assert mounted == "python3 _aitna/akmon/tools/model_routing/init.py"
    assert routing.tool_command("$(akmon path)", "model_routing/gate_pack") == "akmon tool model_routing/gate_pack"


def test_the_akmon_path_sentinel_names_the_wheel_carrier_akmon_tool():
    """C12: the `$(akmon path)` sentinel spells the Python carrier, `akmon tool`, never `npx akmon tool`.

    The corpus folds both spellings to one `{{tool}}`, so the carrier each twin writes for the
    sentinel is pinned here and in `routing.test.mjs` (DV34), never by a scenario.
    """
    assert routing.tool_command("$(akmon path)", "x") == "akmon tool x"
    assert not routing.tool_command("$(akmon path)", "x").startswith("npx ")  # the JS twin's spelling
    # The sentinel is an exact match: anything else is a mounted tree's script.
    assert routing.tool_command("$(akmon path) ", "x") == "python3 $(akmon path) /tools/x.py"


# --------------------------------------------------------------------------------------
# context pressure (design §12) — fill, window, banded throttled notice
# --------------------------------------------------------------------------------------


def _usage(fill: int) -> dict:
    # Split the fill across the three input components like a real cached turn.
    return {
        "input_tokens": 4,
        "cache_read_input_tokens": fill - 1004,
        "cache_creation_input_tokens": 1000,
        "output_tokens": 500,
    }


def test_context_fill_sums_input_components_and_ignores_output():
    assert routing.context_fill(_usage(170000)) == 170000
    assert routing.context_fill({"output_tokens": 500}) is None
    assert routing.context_fill(None) is None


def test_recommended_max_context_default_and_alias_exception():
    assert routing.recommended_max_context(REGISTRY, "claude-opus-4-8") == 200000
    registry = dict(
        REGISTRY, context_pressure={"recommended_max": 200000, "recommended_max_by_alias": {"haiku": 150000}}
    )
    assert routing.recommended_max_context(registry, "claude-haiku-4-5") == 150000
    assert routing.recommended_max_context(registry, "claude-opus-4-8") == 200000


def test_context_pressure_is_a_share_of_the_recommended_max_not_the_model_limit(tmp_path):
    # Measured on a live claude-opus-5 session: 411,203 tokens filled with no compaction. The
    # model's limit is larger; the recommended maximum is not, so the share passes 100%.
    transcript = tmp_path / "t.jsonl"
    _write_transcript(transcript, [_assistant("claude-opus-5", usage=_usage(411203))])
    lines = routing.context_pressure_notice(REGISTRY, transcript, "s3", marker_dir=tmp_path)
    assert lines == ["⚠ context pressure: ~206% of the recommended 200k budget — /compact; new task: /new"]


def test_context_pressure_levels_throttle_and_reset(tmp_path):
    transcript = tmp_path / "t.jsonl"

    def notice(fill: int) -> list[str]:
        _write_transcript(transcript, [_assistant("claude-fable-5", usage=_usage(fill))])
        return routing.context_pressure_notice(REGISTRY, transcript, "s1", marker_dir=tmp_path)

    assert notice(100000) == []  # 50% — below the info level
    info = notice(172000)  # 86% — the info level
    # A reminder to the owner: the share and the command to type — no token count, no advice to
    # the agent.
    assert info == ["ℹ context pressure: ~86% of the recommended 200k budget — /compact"]
    assert notice(190000) == []  # 95% — between the levels, already announced
    warn = notice(200000)  # 100% — the budget itself
    assert warn == ["⚠ context pressure: ~100% of the recommended 200k budget — /compact; new task: /new"]
    assert notice(260000) == []  # 130% — nothing repeats past the budget
    assert notice(40000) == []  # below the info level — the pressure episode resets silently
    assert len(notice(172000)) == 1  # the next episode informs again


def test_context_pressure_notice_silent_without_usage(tmp_path):
    transcript = tmp_path / "t.jsonl"
    _write_transcript(transcript, [_assistant("claude-fable-5")])  # no usage recorded
    assert routing.context_pressure_notice(REGISTRY, transcript, "s2", marker_dir=tmp_path) == []


@pytest.mark.parametrize("info_ratio", ["absent", None, True, 0, 1.0, "0.85"])
def test_without_a_valid_info_ratio_only_the_budget_warns(tmp_path, info_ratio):
    policy: dict = {"recommended_max": 200000}
    if info_ratio != "absent":
        policy["info_ratio"] = info_ratio
    registry = dict(REGISTRY, context_pressure=policy)
    transcript = tmp_path / "t.jsonl"

    def notice(fill: int) -> list[str]:
        _write_transcript(transcript, [_assistant("claude-fable-5", usage=_usage(fill))])
        return routing.context_pressure_notice(registry, transcript, "s2", marker_dir=tmp_path)

    assert notice(190000) == []  # 95% — no info level to reach
    warn = notice(200000)
    assert len(warn) == 1 and warn[0].startswith("⚠") and "new task: /new" in warn[0]


def test_the_shipped_pressure_policy():
    assert REGISTRY["context_pressure"] == {
        "recommended_max": 200000,
        "recommended_max_by_alias": {},
        "info_ratio": 0.85,
    }


def test_context_fill_is_none_unless_every_input_component_is_a_non_negative_int():
    zeros = {"input_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    assert routing.context_fill(zeros) == 0
    # One valid component must not carry a fill on its own.
    mixed = {"input_tokens": 200000, "cache_read_input_tokens": "bad", "cache_creation_input_tokens": None}
    assert routing.context_fill(mixed) is None
    assert routing.context_fill({"input_tokens": 200000}) is None
    assert routing.context_fill(dict(zeros, input_tokens=True)) is None  # a bool is not a count
    assert routing.context_fill(dict(zeros, cache_creation_input_tokens=-1)) is None


def test_context_pressure_notice_silent_on_mixed_malformed_usage(tmp_path):
    transcript = tmp_path / "t.jsonl"
    usage = {"input_tokens": 200000, "cache_read_input_tokens": "bad", "cache_creation_input_tokens": None}
    _write_transcript(transcript, [_assistant("claude-fable-5", usage=usage)])
    assert routing.context_pressure_notice(REGISTRY, transcript, "s4", marker_dir=tmp_path) == []
    assert routing.context_fill_ratio(REGISTRY, transcript) is None


def test_a_non_default_recommended_max_carries_through_notice_and_ratio(tmp_path):
    registry = dict(REGISTRY, context_pressure={"recommended_max": 100000, "info_ratio": 0.85})
    transcript = tmp_path / "t.jsonl"
    _write_transcript(transcript, [_assistant("claude-fable-5", usage=_usage(86000))])
    assert routing.context_fill_ratio(registry, transcript) == pytest.approx(0.86)
    lines = routing.context_pressure_notice(registry, transcript, "s5", marker_dir=tmp_path)
    assert len(lines) == 1 and "~86% of the recommended 100k budget —" in lines[0]


def test_the_legacy_window_keys_are_ignored(tmp_path):
    # A deep-merged overlay can leave the old keys beside the new ones; none is read — neither
    # D2-38's window keys nor the band list `warn_ratios` that C80's two levels replaced.
    legacy = {"window_default": 100000, "windows": {"fable": 50000}, "warn_ratios": [0.4, 0.95]}
    both = dict(REGISTRY, context_pressure=dict(legacy, recommended_max=200000, info_ratio=0.85))
    assert routing.recommended_max_context(both, "claude-fable-5") == 200000
    legacy_only = dict(REGISTRY, context_pressure=legacy)
    assert routing.recommended_max_context(legacy_only, "claude-fable-5") == 200000  # built-in default
    transcript = tmp_path / "t.jsonl"
    _write_transcript(transcript, [_assistant("claude-fable-5", usage=_usage(90000))])
    assert routing.context_pressure_notice(both, transcript, "s6", marker_dir=tmp_path) == []  # 45%, not 90%
    # No info_ratio at all: the legacy list's 0.4 must not stand in for one.
    assert routing.context_pressure_notice(legacy_only, transcript, "s6b", marker_dir=tmp_path) == []


@pytest.mark.parametrize("by_alias", [{"opus": 150000, "opus-5": 300000}, {"opus-5": 300000, "opus": 150000}])
def test_recommended_max_by_alias_takes_the_longest_matching_key(by_alias):
    registry = dict(REGISTRY, context_pressure={"recommended_max": 200000, "recommended_max_by_alias": by_alias})
    assert routing.recommended_max_context(registry, "claude-opus-5") == 300000
    assert routing.recommended_max_context(registry, "claude-opus-4-8") == 150000
    assert routing.recommended_max_context(registry, "claude-fable-5") == 200000


@pytest.mark.parametrize(("fill", "mark"), [(169999, None), (170000, "ℹ"), (199999, "ℹ"), (200000, "⚠")])
def test_context_pressure_levels_start_exactly_at_their_shares(tmp_path, fill, mark):
    transcript = tmp_path / "t.jsonl"
    _write_transcript(transcript, [_assistant("claude-fable-5", usage=_usage(fill))])
    lines = routing.context_pressure_notice(REGISTRY, transcript, "s7", marker_dir=tmp_path)
    if mark is None:
        assert lines == []
    else:
        assert len(lines) == 1 and lines[0].startswith(f"{mark} context pressure:")
        assert ("new task: /new" in lines[0]) == (mark == "⚠")


@pytest.fixture(autouse=True)
def _no_recommended_max_override(monkeypatch):
    # Module-wide: a developer's own override must not leak into the shipped-policy tests.
    monkeypatch.delenv("AKMON_CONTEXT_RECOMMENDED_MAX", raising=False)


def test_the_recommended_max_env_overrides_the_registry_and_every_alias(tmp_path, monkeypatch):
    policy = {"recommended_max": 200000, "recommended_max_by_alias": {"opus": 300000}, "info_ratio": 0.85}
    registry = dict(REGISTRY, context_pressure=policy)
    monkeypatch.setenv("AKMON_CONTEXT_RECOMMENDED_MAX", "100000")
    assert routing.recommended_max_context(registry, "claude-opus-5") == 100000
    assert routing.recommended_max_context(registry, "claude-fable-5") == 100000
    transcript = tmp_path / "t.jsonl"
    _write_transcript(transcript, [_assistant("claude-fable-5", usage=_usage(86000))])
    assert routing.context_fill_ratio(registry, transcript) == pytest.approx(0.86)
    lines = routing.context_pressure_notice(registry, transcript, "s8", marker_dir=tmp_path)
    assert len(lines) == 1 and "~86% of the recommended 100k budget —" in lines[0]


@pytest.mark.parametrize("value", ["", " ", "0", "-5", "150k", "1e5", "2.5", "abc"])
def test_a_recommended_max_env_that_is_not_a_positive_integer_is_ignored(monkeypatch, value):
    monkeypatch.setenv("AKMON_CONTEXT_RECOMMENDED_MAX", value)
    assert routing.recommended_max_context(REGISTRY, "claude-opus-5") == 200000


@pytest.mark.parametrize(
    ("maximum", "shown"), [("1", "1"), ("999", "999"), ("1500", "1500"), ("200000", "200k"), ("250000", "250k")]
)
def test_the_recommended_max_is_shown_exactly_unless_a_whole_thousand(tmp_path, monkeypatch, maximum, shown):
    monkeypatch.setenv("AKMON_CONTEXT_RECOMMENDED_MAX", maximum)
    transcript = tmp_path / "t.jsonl"
    # ``_usage`` splits off 1,004 fixed tokens, so a fill below that is written out directly.
    usage = {"input_tokens": int(maximum), "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    _write_transcript(transcript, [_assistant("claude-fable-5", usage=usage)])
    lines = routing.context_pressure_notice(REGISTRY, transcript, "s9", marker_dir=tmp_path)
    assert len(lines) == 1 and f"~100% of the recommended {shown} budget —" in lines[0]


@pytest.mark.parametrize("jump", [False, True])
def test_the_budget_warns_once_per_episode_also_on_a_jump(tmp_path, jump):
    # Warn fires once per pressure episode — at 100%, or at the first fill past it when the fill
    # jumps — and never again past the budget until a fill below the info level resets it.
    transcript = tmp_path / "t.jsonl"

    def notice(fill: int) -> list[str]:
        _write_transcript(transcript, [_assistant("claude-fable-5", usage=_usage(fill))])
        return routing.context_pressure_notice(REGISTRY, transcript, "s11", marker_dir=tmp_path)

    if not jump:
        assert len(notice(172000)) == 1  # 86% — the info level
        warn = notice(200000)  # 100%
    else:
        warn = notice(250000)  # 125% on the first observation — straight past the budget
    assert len(warn) == 1 and warn[0].startswith("⚠") and "new task: /new" in warn[0]
    assert notice(250000) == []
    assert notice(300000) == []  # 150% — still silent
    assert notice(40000) == []  # the episode resets
    assert len(notice(250000)) == 1  # the next episode gets its one warning


def test_the_pressure_marker_defaults_to_the_shared_temp_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    transcript = tmp_path / "t.jsonl"
    _write_transcript(transcript, [_assistant("claude-fable-5", usage=_usage(172000))])
    session = f"cp-{uuid.uuid4()}"
    assert len(routing.context_pressure_notice(REGISTRY, transcript, session)) == 1
    assert (tmp_path / f"akmon-context-pressure-{session}").read_text(encoding="utf-8") == "0"


def test_hook_user_prompt_submit_pressure_notice_reaches_the_owner_only(tmp_path):
    # The reminder is the owner's: `systemMessage` only — the model has nothing to do with it.
    root = _init_project(tmp_path, "fable")
    transcript = tmp_path / "t.jsonl"
    _write_transcript(transcript, [_assistant("claude-fable-5", usage=_usage(172000))])  # no switch, 86%
    result = _load_hook().model_routing_result(
        root,
        {
            "hook_event_name": "UserPromptSubmit",
            "transcript_path": str(transcript),
            # The hook uses the real temp dir for its marker — a uuid keeps runs isolated.
            "session_id": f"cp-{uuid.uuid4()}",
        },
    )
    assert result.system_message == "ℹ context pressure: ~86% of the recommended 200k budget — /compact"
    assert result.additional_context is None


def test_hook_session_start_shows_the_info_level_to_the_owner_only(tmp_path):
    # SessionStart hands the owner only its warning lines; the info level is the owner's too,
    # though it carries the ℹ mark rather than ⚠ — and it stays out of the model's context.
    root = _init_project(tmp_path, "fable")
    transcript = tmp_path / "t.jsonl"
    _write_transcript(transcript, [_assistant("claude-fable-5", usage=_usage(172000))])  # no switch, 86%
    result = _load_hook().model_routing_result(
        root,
        {
            "hook_event_name": "SessionStart",
            "transcript_path": str(transcript),
            "session_id": f"cp-{uuid.uuid4()}",
        },
    )
    assert "ℹ context pressure: ~86%" in (result.system_message or "")
    assert "context pressure" not in result.additional_context
    assert "model routing:" in result.additional_context  # the status line still reaches the model


# --------------------------------------------------------------------------------------
# mount-decoupled resolution (ADR 0009 §4): package mode has no `<dev root>/akmon` at all
# --------------------------------------------------------------------------------------


def _make_package_project(tmp_path: Path, *, stale_mount: bool = False) -> Path:
    (tmp_path / "AGENTS.md").write_text("# AGENTS\n", encoding="utf-8")
    (tmp_path / "_aitna").mkdir(parents=True, exist_ok=True)
    (tmp_path / "_aitna" / ".akmon.toml").write_text('mount = "package"\n', encoding="utf-8")
    if stale_mount:
        stale = tmp_path / "_aitna" / "akmon" / "tools" / "model_routing"
        stale.mkdir(parents=True)
        (stale / "registry.json").write_text(json.dumps({"anthropic": {}}), encoding="utf-8")
    return tmp_path


def test_standard_tree_root_is_the_mount_when_mounted(tmp_path):
    root = _make_project(tmp_path)
    assert _load_init()._standard_tree_root(root) == root / "_aitna" / "akmon"


def test_standard_tree_root_falls_back_to_its_own_tree_in_package_mode(tmp_path):
    root = _make_package_project(tmp_path)
    assert _load_init()._standard_tree_root(root) == _AKMON


def test_standard_tree_root_reads_the_mount_field_through_an_inline_comment(tmp_path):
    root = _make_package_project(tmp_path, stale_mount=True)
    (root / "_aitna" / ".akmon.toml").write_text('mount = "package"  # ADR 0009 §4\n', encoding="utf-8")
    assert _load_init()._standard_tree_root(root) == _AKMON


def test_standard_tree_root_ignores_a_stale_mount_in_package_mode(tmp_path):
    """The recorded mode decides, not a leftover directory from a prior mount mode."""
    root = _make_package_project(tmp_path, stale_mount=True)
    assert _load_init()._standard_tree_root(root) == _AKMON


def test_init_runs_in_package_mode_against_the_shipped_registry(tmp_path):
    root = _make_package_project(tmp_path)
    assert _load_init().main(["--project-root", str(root), "--available", "small,medium,large"]) == 0
    assert sorted((root / ".claude" / "agents").glob("k_*.md"))


# --------------------------------------------------------------------------------------
# C32 — task-kind floors and the escalation path are read, not just recorded
# --------------------------------------------------------------------------------------


def _ladder_config(orchestrator: str, ladder: list[str]) -> dict:
    binding = routing.compute_binding(REGISTRY, orchestrator, available=ladder)
    return routing.local_config(binding, REGISTRY, second_opinion=False, available=ladder)


_LADDER = ["haiku", "sonnet", "opus"]


def test_floor_gap_when_the_reasoner_follows_an_orchestrator_below_the_corridor():
    gaps = routing.floor_gaps(_ladder_config("sonnet", _LADDER))
    assert gaps == [routing.FloorGap(kind="quant-derivation", agent="k_reasoner", floor="opus", bound="sonnet")]


def test_no_floor_gap_with_the_orchestrator_on_the_top_rung():
    assert routing.floor_gaps(_fresh_config()) == []


def test_no_floor_gap_under_semantic_fallback():
    binding = routing.compute_binding(REGISTRY, "large", available=None)
    config = routing.local_config(binding, REGISTRY, second_opinion=False, available=None)
    assert routing.floor_gaps(config) == []


def test_status_lines_name_the_floor_gap_and_the_override():
    config = _ladder_config("sonnet", _LADDER)
    joined = "\n".join(routing.status_lines(config, REGISTRY, "x", None))
    assert "⚠ task kind quant-derivation has a opus floor, but k_reasoner is bound to sonnet" in joined
    assert "with model=opus" in joined


def test_rebind_notice_carries_the_floor_gap():
    config = _ladder_config("sonnet", _LADDER)
    assert "quant-derivation has a opus floor" in "\n".join(routing.rebind_notice(config, REGISTRY))


def test_status_lines_name_the_escalation_path_only_with_a_bound_ladder():
    bound = "\n".join(routing.status_lines(_ladder_config("large", ["small", "medium", "large"]), REGISTRY, "x", None))
    assert "(escalation path: medium)" in bound
    binding = routing.compute_binding(SEMANTIC_REGISTRY, "large", available=None)
    semantic = routing.local_config(binding, SEMANTIC_REGISTRY, second_opinion=False, available=None)
    assert "escalation path" not in "\n".join(routing.status_lines(semantic, SEMANTIC_REGISTRY, "x", None))
    committed = routing.local_config(
        routing.compute_binding(REGISTRY, "opus"), REGISTRY, second_opinion=False, available=None
    )
    assert "(escalation path: sonnet)" in "\n".join(routing.status_lines(committed, REGISTRY, "x", None))


def test_delegation_floor_warning_is_conditional_on_the_kind_and_silenced_by_an_override():
    config = _ladder_config("sonnet", _LADDER)
    warning = routing.delegation_floor_warning(config, "k_reasoner", None)
    assert warning is not None
    assert "quant-derivation (floor opus)" in warning
    assert routing.delegation_floor_warning(config, "k_reasoner", "opus") is None
    assert routing.delegation_floor_warning(config, "k_reasoner", "sonnet") is not None
    assert routing.delegation_floor_warning(config, "k_explorer", None) is None


def test_the_delegation_floor_warning_speaks_to_the_owner():
    """C32 review: its reader is the owner (systemMessage), so it states the fact and carries no
    advice addressed to the agent."""
    warning = routing.delegation_floor_warning(_ladder_config("sonnet", _LADDER), "k_reasoner", None)
    assert warning == "k_reasoner runs on sonnet, below the floor of quant-derivation (floor opus)"


def test_the_delegation_floor_directive_speaks_to_the_orchestrator():
    """ADR 0006 item 4: the model's copy names the override per open kind, silent with the owner's (M209).

    The hook is PreToolUse and does not block, so the call already runs: the directive applies from
    the next call on and never asks for a re-issue, which would run the subagent twice.
    """
    config = _ladder_config("sonnet", _LADDER)
    directive = routing.delegation_floor_directive(config, "k_reasoner", None)
    assert directive.startswith("k_reasoner is bound to sonnet, below a task-kind floor")
    assert "from the next call on" in directive
    assert "re-issue" not in directive
    assert directive.endswith("delegate quant-derivation with model=opus")
    for model in ("opus", "fable", "sonnet", None):
        warned = routing.delegation_floor_warning(config, "k_reasoner", model) is not None
        assert (routing.delegation_floor_directive(config, "k_reasoner", model) is not None) == warned
    assert routing.delegation_floor_directive(config, "k_explorer", None) is None


# --------------------------------------------------------------------------------------
# C33 — tolerant zone markers, the convention where the orchestrator reads it, unlabelled warn
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("description", "expected"),
    [
        ("zone:auth check tokens", ("auth", "check tokens")),
        ("Zone:auth, check tokens", ("auth", "check tokens")),
        ("[ zone : auth ] check tokens", ("auth", "check tokens")),
        ("[ZONE:auth] check tokens", ("auth", "check tokens")),
        ("zone:auth", ("auth", "")),
        ("zone: the auth module", (None, "zone: the auth module")),
        ("mid-sentence zone:auth stays prose", (None, "mid-sentence zone:auth stays prose")),
        ("[zone:Auth] check", ("Auth", "check")),
        ("zone:hooks.delegation-log_2 check", ("hooks.delegation-log_2", "check")),
    ],
)
def test_parse_zone_tolerates_the_observed_spellings(description, expected):
    assert routing.parse_zone(description) == expected


@pytest.mark.parametrize(
    "description",
    ["[zone:-] check", "zone:[auth] check", "zone:auth]x check", "[zone:_auth] check", "[zone:a b] check"],
)
def test_an_odd_label_is_no_label(description):
    """C33 review: a label starts with a letter or digit and holds only letters, digits, - _ ."""
    assert routing.parse_zone(description) == (None, "check")


def _entry(session: str, zone: str | None, subagent: str = "k_explorer") -> routing.DelegationEntry:
    return routing.DelegationEntry("t", session, subagent, None, zone, "d")


def test_unlabelled_fanout_warns_only_in_a_zoned_session():
    earlier = [_entry("s1", "auth"), _entry("s1", "io"), _entry("s2", None)]
    warning = routing.unlabelled_fanout_warning(earlier, "s1", "k_explorer", None)
    assert warning is not None and "(auth, io)" in warning
    assert "[zone:<label>]" not in warning  # the owner's copy states the fact, no advice to the agent
    assert routing.unlabelled_fanout_warning(earlier, "s2", "k_explorer", None) is None
    assert routing.unlabelled_fanout_warning(earlier, "s1", "k_explorer", "auth") is None


def test_unlabelled_fanout_directive_tells_the_orchestrator_to_label():
    """ADR 0006 item 4: the model's copy, silent exactly where the owner's warning is (M209)."""
    earlier = [_entry("s1", "auth"), _entry("s1", "io")]
    directive = routing.unlabelled_fanout_directive(earlier, "s1", "k_explorer", None)
    assert directive is not None and "(auth, io)" in directive
    assert "label fan-out calls with [zone:<label>]" in directive
    assert "re-issue" not in directive
    assert routing.unlabelled_fanout_directive(earlier, "s1", "k_explorer", "auth") is None
    assert routing.unlabelled_fanout_directive(earlier, "s1", "k_auditor", None) is None
    assert routing.unlabelled_fanout_directive(earlier, None, "k_explorer", None) is None


def test_unlabelled_fanout_exempts_the_auditor_host_agents_and_missing_sessions():
    earlier = [_entry("s1", "auth")]
    assert routing.unlabelled_fanout_warning(earlier, "s1", "k_auditor", None) is None
    assert routing.unlabelled_fanout_warning(earlier, "s1", "general-purpose", None) is None
    assert routing.unlabelled_fanout_warning(earlier, None, "k_explorer", None) is None


def test_zone_convention_reaches_fanout_agents_and_the_status_line_not_the_auditor():
    binding = routing.compute_binding(REGISTRY, "large", available=["small", "medium", "large"])
    by_name = {spec.name: routing.agent_file_content(spec, binding) for spec in routing.agent_specs()}
    frontmatter = {name: text.split("---")[1] for name, text in by_name.items()}
    squashed = {name: " ".join(fm.split()) for name, fm in frontmatter.items()}
    assert all(routing.zone_convention() in text for name, text in squashed.items() if name != "k_auditor")
    assert routing.zone_convention() not in squashed["k_auditor"]
    assert routing.zone_convention() in "\n".join(routing.status_lines(_fresh_config(), REGISTRY, "x", None))


# --------------------------------------------------------------------------------------
# C25 — the gate's count floors: what counts as an item, and what the hold asks for
# --------------------------------------------------------------------------------------

_REVIEW_RULE = routing.gate_rule_for("review")
_ARCHITECT_RULE = routing.gate_rule_for("architect")

_FINDINGS_TURN = """Here is the pass.

## Findings

- F1 · the thing is wrong
  - a nested detail, part of F1
- F2 · the other thing
- F3 · and this

## Next steps

- not a finding
"""


def test_only_items_under_the_counted_section_count():
    assert routing.count_gate_items(_FINDINGS_TURN, _REVIEW_RULE) == 3
    assert routing.count_gate_items(_FINDINGS_TURN, _ARCHITECT_RULE) == 0


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("## Findings\n\n1. one\n2. two\n3. three\n", 3),
        ("**Findings**\n\n- one\n- two\n", 2),
        ("### 3 findings\n\n- one\n- two\n- three\n", 3),
        ("## Findings\n\n| id | what |\n|---|---|\n| F1 | a |\n| F2 | b |\n", 2),
        ("## Findings\n\nProse only, no items.\n", 0),
        ("## Summary\n\n- one\n- two\n- three\n", 0),
        ("## Findings\n\n- one\n\n### Detail\n\n- still inside the section\n", 2),
        ("## Findings\n\n- one\n\n## Findings (second pass)\n\n- two\n", 2),
    ],
    ids=[
        "numbered",
        "bold-heading",
        "count-in-heading",
        "table",
        "prose",
        "other-heading",
        "subsection",
        "two-sections",
    ],
)
def test_the_structural_count_reads_the_shapes_a_role_actually_writes(body, expected):
    assert routing.count_gate_items(body, _REVIEW_RULE) == expected


@pytest.mark.parametrize(
    ("triggers", "expected"),
    [
        ({"review_min_findings": 3}, 3),
        ({}, None),
        ({"review_min_findings": 0}, None),
        ({"review_min_findings": True}, None),
    ],
    ids=["count", "absent", "zero", "bool"],
)
def test_a_floor_is_a_positive_count_or_no_floor_at_all(triggers, expected):
    assert routing.gate_threshold({"gate_triggers": triggers}, _REVIEW_RULE) == expected


def test_the_shipped_registry_carries_both_floors():
    registry = routing.load_registry(_AKMON)
    assert routing.gate_threshold(registry, _REVIEW_RULE) == 3
    assert routing.gate_threshold(registry, _ARCHITECT_RULE) == 2


@pytest.mark.parametrize(
    ("role", "body", "held"),
    [
        ("review", _FINDINGS_TURN, True),
        ("review", "## Findings\n\n- one\n- two\n", False),
        ("architect", "## Options\n\n- A\n- B\n", True),
        ("architect", "## Alternatives\n\n- A\n", False),
        ("engineer", _FINDINGS_TURN, False),
        (None, _FINDINGS_TURN, False),
    ],
    ids=["at-floor", "below-floor", "options", "one-option", "role-without-a-gate", "no-role"],
)
def test_the_gate_asks_only_at_or_above_its_own_floor(role, body, held):
    registry = {"gate_triggers": {"review_min_findings": 3, "architect_min_options": 2}}
    request = routing.gate_audit_request(registry, {}, role, body, "akmon tool model_routing/gate_pack")
    assert (request is not None) is held


def test_the_request_names_the_count_the_floor_and_the_routed_auditor():
    registry = {"gate_triggers": {"review_min_findings": 3}}
    config = {"binding": {"auditor": "big"}, "available": ["small", "big"]}
    request = routing.gate_audit_request(registry, config, "review", _FINDINGS_TURN, "GP")
    assert "over the gate-pack (`GP`)" in request
    assert "3 findings" in request
    assert "review_min_findings" in request and "floor of 3" in request
    assert "`k_auditor` (model=big)" in request
    assert "skipping" in request  # the flows allow the skip; only the silence is removed
    assert "(model=" not in routing.gate_audit_request(registry, {}, "review", _FINDINGS_TURN, "GP")


def test_one_hold_per_gate_keyed_by_the_counted_material(tmp_path):
    more = _FINDINGS_TURN.replace("- F3 · and this\n", "- F3 · and this\n- F4 · one more\n")
    other = _FINDINGS_TURN.replace("the thing is wrong", "a different defect")
    assert routing.gate_audit_once("review", _FINDINGS_TURN, "s1", marker_dir=tmp_path) is True
    assert routing.gate_audit_once("review", _FINDINGS_TURN, "s1", marker_dir=tmp_path) is False
    assert routing.gate_audit_once("review", more, "s1", marker_dir=tmp_path) is True
    # C25 review: 3 → 4 → 3 over the same material does not hold the first material again,
    assert routing.gate_audit_once("review", _FINDINGS_TURN, "s1", marker_dir=tmp_path) is False
    # and the same count over different material is a different gate.
    assert routing.count_gate_items(other, _REVIEW_RULE) == routing.count_gate_items(_FINDINGS_TURN, _REVIEW_RULE)
    assert routing.gate_audit_once("review", other, "s1", marker_dir=tmp_path) is True
    assert routing.gate_audit_once("review", _FINDINGS_TURN, "s2", marker_dir=tmp_path) is True
    # An unidentified session never claims a shared marker (C36): it asks every time.
    assert routing.gate_audit_once("review", _FINDINGS_TURN, None, marker_dir=tmp_path) is True
    assert routing.gate_audit_once("review", _FINDINGS_TURN, None, marker_dir=tmp_path) is True
    assert routing.gate_audit_once("engineer", _FINDINGS_TURN, "s3", marker_dir=tmp_path) is False


def test_the_gate_marker_ignores_what_lies_outside_the_counted_sections():
    reworded = "A new preamble.\n\n" + _FINDINGS_TURN.replace(
        "## Next steps\n\n- not a finding\n", "## Later\n\n- else\n"
    )
    assert routing.gate_audit_marker_kind(reworded, _REVIEW_RULE) == routing.gate_audit_marker_kind(
        _FINDINGS_TURN, _REVIEW_RULE
    )
    assert routing.gate_section_text(_FINDINGS_TURN, _REVIEW_RULE) == (
        "- F1 · the thing is wrong\n  - a nested detail, part of F1\n- F2 · the other thing\n- F3 · and this"
    )


def test_the_local_config_reader_tolerates_absence_and_damage(tmp_path):
    assert routing.read_local_config(tmp_path) == {}
    config = tmp_path / routing.local_config_rel()
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text("{not json", encoding="utf-8")
    assert routing.read_local_config(tmp_path) == {}
    config.write_text('["a list is not a config"]', encoding="utf-8")
    assert routing.read_local_config(tmp_path) == {}
    config.write_text('{"orchestrator": "big"}', encoding="utf-8")
    assert routing.read_local_config(tmp_path) == {"orchestrator": "big"}


def test_a_linked_worktree_reads_the_main_checkouts_config_until_it_has_its_own(tmp_path):
    """C243: git ignores the file, so a worktree of an initialized project starts without it."""
    main, linked = tmp_path / "main", tmp_path / "main" / ".worktrees" / "C1-demo.1"
    main.mkdir()
    (main / "AGENTS.md").write_text("# AGENTS\n", encoding="utf-8")
    git = ["git", "-C", str(main), "-c", "user.name=t", "-c", "user.email=t@t"]
    for args in (["init", "-q"], ["add", "AGENTS.md"], ["commit", "-qm", "x"]):
        subprocess.run([*git, *args], check=True, capture_output=True)
    subprocess.run([*git, "worktree", "add", "-q", "-b", "job", str(linked)], check=True, capture_output=True)
    assert routing.read_local_config(linked) == {}
    for root, model in ((main, "big"), (linked, "small")):
        config = root / routing.local_config_rel()
        config.parent.mkdir(parents=True)
        config.write_text(json.dumps({"orchestrator": model}), encoding="utf-8")
        assert routing.read_local_config(linked) == {"orchestrator": model}
    assert routing.read_local_config(main) == {"orchestrator": "big"}


def test_a_heading_is_split_into_words_in_any_script(tmp_path):
    """C98: a latin-only split read every non-latin heading as wordless, so nothing counted.

    The shipped nouns are English, so a Cyrillic heading still opens no section — what the
    fix removes is the script dependence, leaving the noun list the only lever.
    """
    assert routing._HEADING_WORD_RE.findall("две находки") == ["две", "находки"]
    assert routing._HEADING_WORD_RE.findall("3 findings") == ["findings"]
    assert routing._opens_section("Находки — findings", _REVIEW_RULE.headings) is True
    assert routing._opens_section("Находки", _REVIEW_RULE.headings) is False
    # The three-word window counts real words, so a noun buried past them stays uncounted.
    assert routing._opens_section("разбор находок по зонам finding", _REVIEW_RULE.headings) is False
    assert routing.count_gate_items("## Находки — findings\n\n- a\n- b\n", _REVIEW_RULE) == 2


# --------------------------------------------------------------------------------------
# C102: agents.json — the shared routing texts and tables
# --------------------------------------------------------------------------------------


def test_agents_data_pins_the_structure_and_characteristic_texts():
    data = json.loads((_ROUTING_DIR / "agents.json").read_text(encoding="utf-8"))
    assert set(data) == {
        "generated_banner",
        "generated_banners_earlier",
        "tool_command",
        "zone_convention",
        "overlay_name",
        "local_overlay_rel",
        "local_aliases_rel",
        "default_model_token",
        "catalog_errors",
        "alias_errors",
        "effort_errors",
        "launch_errors",
        "launch",
        "overlay_errors",
        "local_config_rel",
        "delegation_log_rel",
        "agents_dir_rel",
        "settings_probe_names",
        "retired_second_opinion_keys",
        "retired_key_errors",
        "agent_specs",
        "status_lines",
        "init_instruction",
        "rebind_notice",
        "unlabelled_fanout_warning",
        "unlabelled_fanout_directive",
        "unpinnable_model",
        "opinion_skip_reasons",
        "opinion_asks",
        "opinion_status",
        "session_unknown",
        "opinion_ladder_unknown",
        "session_family_unknown",
        "vendor_unknown",
        "vendor_is_carrier",
        "hook_overlay_error",
        "compute_binding_warnings",
        "role_matrix_warning",
        "role_matrix_directive",
        "floor_gap_line",
        "delegation_floor_warning",
        "delegation_floor_directive",
        "context_pressure",
        "staleness",
        "ladder_errors",
    }
    assert data["generated_banner"] == (
        "Generated by akmon's model_routing/init tool from registry.json — edit the registry "
        "or the project overlay, not this file."
    )
    # The banner before C108 named the tool file; agents generated then must still be swept.
    assert data["generated_banners_earlier"] == [
        "Generated by akmon tools/model_routing/init.py from registry.json — edit the registry "
        "or the project overlay, not this file."
    ]
    assert data["tool_command"] == {
        "mount": "python3 {{runtime_root}}/tools/{{tool}}.py",
        "python": "akmon tool {{tool}}",
        "node": "npx akmon tool {{tool}}",
    }
    assert data["zone_convention"] == "In a zoned fan-out, start each call's description with [zone:<label>]."
    assert data["overlay_name"] == "model-routing.json"
    assert data["local_overlay_rel"] == ".local/model-routing.json"
    assert data["local_aliases_rel"] == ".local/model-aliases.json"
    assert data["default_model_token"] == "default"
    assert data["settings_probe_names"] == ["settings.local.json", "settings.json"]
    assert data["retired_second_opinion_keys"] == {
        "policy": ["diversity_ladder"],
        "vendor": ["second_opinion"],
        "config": ["second_opinion_provider", "second_opinion_fallback_model"],
    }
    specs = data["agent_specs"]
    assert [s["name"] for s in specs] == [
        "k_explorer",
        "k_mechanic",
        "k_validator",
        "k_implementer",
        "k_reasoner",
        "k_auditor",
    ]
    assert all(set(s) == {"name", "tier", "description", "tools", "body", "kinds"} for s in specs)
    assert specs[0]["body"].startswith("You are the **explorer** delegate")
    assert specs[0]["tools"] == "Read, Grep, Glob, Bash"
    assert specs[1]["tools"] is None
    assert specs[5]["kinds"] == ["audit"]
    assert data["staleness"]["no_config"] == "no local config — model routing is not initialized"


def test_the_routing_loader_reads_exactly_agents_json(monkeypatch):
    seen: list[Path] = []

    def spy(path: Path):
        seen.append(path)
        return json.loads(path.read_text(encoding="utf-8"))

    monkeypatch.setattr(jsondata, "read", spy)
    routing.generated_banner()
    routing.agent_specs()
    assert len(seen) == 2
    assert all(path == _ROUTING_DIR / "agents.json" for path in seen)


def test_a_missing_agents_json_raises_from_public_functions(monkeypatch):
    def broken(path: Path):
        raise jsondata.DataFileError(f"akmon data file missing: {path}")

    monkeypatch.setattr(jsondata, "read", broken)
    with pytest.raises(jsondata.DataFileError):
        routing.status_lines({"orchestrator": "o"}, REGISTRY, "rt", None)
    with pytest.raises(jsondata.DataFileError):
        routing.agent_specs()
    with pytest.raises(jsondata.DataFileError):
        routing.staleness({}, REGISTRY, None)


def test_routing_gate_data_loader_reads_exactly_gate_json(monkeypatch):
    seen: list[Path] = []

    def spy(path: Path):
        seen.append(path)
        return json.loads(path.read_text(encoding="utf-8"))

    monkeypatch.setattr(jsondata, "read", spy)
    routing.gate_rules()
    assert seen == [_ROUTING_DIR / "gate.json"]


def test_a_missing_gate_json_raises_from_gate_rules(monkeypatch):
    def broken(path: Path):
        raise jsondata.DataFileError(f"akmon data file missing: {path}")

    monkeypatch.setattr(jsondata, "read", broken)
    with pytest.raises(jsondata.DataFileError):
        routing.gate_rules()
    with pytest.raises(jsondata.DataFileError):
        routing.gate_rule_for("review")


# --------------------------------------------------------------------------------------
# ADR-0004/D04 — the committed harness ladder, the auditor-only rung, the order check
# --------------------------------------------------------------------------------------


def _agent_model(root: Path, agent: str) -> str | None:
    text = (root / ".claude" / "agents" / f"{agent}.md").read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if line.startswith("model: ")]
    return lines[0].removeprefix("model: ") if lines else None


def _recorded_config(root: Path) -> dict:
    return json.loads((root / routing.local_config_rel()).read_text(encoding="utf-8"))


def test_selection_ladder_prefers_the_given_list_then_the_committed_ladder_then_semantic():
    assert routing.selection_ladder(REGISTRY, "anthropic", ["small", "large"]) == (["small", "large"], False)
    assert routing.selection_ladder(REGISTRY, "anthropic", None) == (LADDER, False)
    assert routing.selection_ladder(REGISTRY, "anthropic", []) == (LADDER, False)
    assert routing.selection_ladder(REGISTRY, "openai", None) == (["luna", "terra", "sol"], False)
    assert routing.selection_ladder(SEMANTIC_REGISTRY, "anthropic", None) == (["worker", "mid", "strongest"], True)


def test_selection_ladder_strips_auditor_only_rungs_and_keeps_the_order():
    assert routing.selection_ladder(REGISTRY, "anthropic", ["haiku", "fable", "sonnet", "opus"])[0] == LADDER
    assert routing.selection_ladder(REGISTRY, "openai", ["luna", "terra", "sol", "astra"])[0] == [
        "luna",
        "terra",
        "sol",
    ]
    # A list holding nothing but auditor-only rungs binds nothing: the committed ladder answers.
    assert routing.selection_ladder(REGISTRY, "anthropic", ["fable"]) == (LADDER, False)


def test_check_ladder_order_accepts_the_committed_order_and_ignores_other_aliases():
    routing.check_ladder_order(REGISTRY, "anthropic", ["haiku", "sonnet", "opus", "fable"])
    routing.check_ladder_order(REGISTRY, "anthropic", ["fable", "haiku", "mystery", "opus"])
    routing.check_ladder_order(REGISTRY, "anthropic", ["opus"])
    routing.check_ladder_order(SEMANTIC_REGISTRY, "anthropic", ["opus", "haiku"])  # no committed ladder: any order


@pytest.mark.parametrize(
    "given", [["opus", "sonnet", "haiku", "fable"], ["sonnet", "haiku"], ["haiku", "opus", "sonnet"]]
)
def test_check_ladder_order_raises_naming_the_list_and_the_expected_order(given):
    with pytest.raises(ValueError, match="haiku,sonnet,opus") as raised:
        routing.check_ladder_order(REGISTRY, "anthropic", given)
    assert ",".join(given) in str(raised.value)


def test_check_auditor_opt_in_accepts_an_auditor_only_rung_or_a_ladder_rung():
    routing.check_auditor_opt_in(REGISTRY, "anthropic", None, "fable")
    routing.check_auditor_opt_in(REGISTRY, "anthropic", None, "sonnet")
    routing.check_auditor_opt_in(REGISTRY, "anthropic", ["haiku", "sonnet", "opus", "fable"], "fable")
    routing.check_auditor_opt_in(REGISTRY, "openai", None, "astra")


def test_check_auditor_opt_in_refuses_an_unknown_alias_and_an_unlisted_one():
    with pytest.raises(ValueError, match="--auditor mystery is not a rung"):
        routing.check_auditor_opt_in(REGISTRY, "anthropic", None, "mystery")
    with pytest.raises(ValueError, match=r"--auditor astra is not a rung of the anthropic ladder"):
        routing.check_auditor_opt_in(REGISTRY, "anthropic", None, "astra")
    with pytest.raises(ValueError, match=r"must also be listed in --available \(haiku,sonnet,opus\)"):
        routing.check_auditor_opt_in(REGISTRY, "anthropic", ["haiku", "sonnet", "opus"], "fable")


def test_binding_binds_the_committed_ladder_without_available():
    binding = routing.compute_binding(REGISTRY, "opus")
    assert binding.semantic_fallback is False
    assert (binding.worker, binding.mid, binding.reasoner, binding.auditor) == ("haiku", "sonnet", "opus", "opus")
    assert binding.escalation == ("sonnet",)
    assert binding.warning is None
    assert binding.auditor_opt_in is None


def test_binding_never_binds_an_auditor_only_rung_below_the_auditor():
    for orchestrator in ("sonnet", "opus", "fable"):
        binding = routing.compute_binding(REGISTRY, orchestrator, ["haiku", "sonnet", "opus", "fable"])
        assert "fable" not in (binding.worker, binding.mid, binding.reasoner, binding.auditor, *binding.escalation)
    # An unordered list (with the auditor-only alias first) no longer inverts the ladder here.
    binding = routing.compute_binding(REGISTRY, "opus", ["fable", "haiku", "sonnet", "opus"])
    assert (binding.worker, binding.mid, binding.auditor) == ("haiku", "sonnet", "opus")


def test_binding_opt_in_sets_only_the_auditor():
    binding = routing.compute_binding(REGISTRY, "opus", None, "anthropic", "fable")
    assert binding.auditor == "fable"
    assert binding.auditor_opt_in == "fable"
    assert (binding.worker, binding.mid, binding.reasoner, binding.escalation) == (
        "haiku",
        "sonnet",
        "opus",
        ("sonnet",),
    )
    assert binding.warning is None


def test_openai_binds_its_committed_ladder_by_default():
    binding = routing.compute_binding(REGISTRY, "sol", None, "openai")
    assert (binding.worker, binding.mid, binding.reasoner, binding.auditor) == ("luna", "terra", "sol", "sol")
    assert routing.compute_binding(REGISTRY, "sol", None, "openai", "astra").auditor == "astra"


def test_bound_model_for_reports_the_opted_in_auditor_outside_the_ladder():
    config = {
        "binding": {"worker": "haiku", "mid": "sonnet", "reasoner": "opus", "auditor": "fable"},
        "available": LADDER,
        "auditor_opt_in": "fable",
    }
    assert routing.bound_model_for(config, "k_auditor") == "fable"
    assert routing.bound_model_for(config, "k_explorer") == "haiku"
    # Without the recorded opt-in the same value outside the ladder is refused, and it never pins a worker tier.
    assert routing.bound_model_for({**config, "auditor_opt_in": None}, "k_auditor") is None
    assert routing.bound_model_for({**config, "binding": {"worker": "fable"}}, "k_explorer") is None


def test_detection_aliases_are_the_ladder_plus_the_auditor_only_rungs():
    config = {"vendor": "anthropic", "available": LADDER}
    assert routing.detection_aliases(REGISTRY, config) == ["haiku", "sonnet", "opus", "fable"]
    assert routing.detection_aliases(REGISTRY, {"vendor": "anthropic", "available": None}) == []
    assert routing.detection_aliases(REGISTRY, {}) == []


def test_rebind_to_reuses_the_recorded_auditor_opt_in(tmp_path):
    root = _make_project(tmp_path)
    assert _load_init().main(["--project-root", str(root), "--orchestrator", "sonnet", "--auditor", "fable"]) == 0
    registry = routing.load_registry(root / "_aitna" / "akmon", root)
    config = _recorded_config(root)
    assert config["auditor_opt_in"] == "fable"

    binding, _ = routing.rebind_to(root, registry, config, "opus")
    assert binding.auditor == "fable"
    assert _agent_model(root, "k_auditor") == "fable"
    assert _agent_model(root, "k_reasoner") == "opus"
    assert _recorded_config(root)["auditor_opt_in"] == "fable"


def test_init_without_available_pins_every_delegate_to_the_committed_ladder(tmp_path):
    root = _make_project(tmp_path)
    assert _load_init().main(["--project-root", str(root)]) == 0
    for agent in ("k_explorer", "k_mechanic", "k_validator"):
        assert _agent_model(root, agent) == "haiku"
    assert _agent_model(root, "k_implementer") == "sonnet"
    assert _agent_model(root, "k_reasoner") == "opus"  # follows the orchestrator, the top of the ladder
    assert _agent_model(root, "k_auditor") == "opus"
    config = _recorded_config(root)
    assert config["orchestrator"] == "opus"
    assert config["available"] == LADDER
    assert config["auditor_opt_in"] is None


def test_init_with_an_auditor_only_alias_listed_never_binds_it_below_the_auditor(tmp_path):
    root = _make_project(tmp_path)
    assert _load_init().main(["--project-root", str(root), "--available", "haiku,sonnet,opus,fable"]) == 0
    assert [_agent_model(root, agent) for agent in ("k_explorer", "k_implementer", "k_reasoner", "k_auditor")] == [
        "haiku",
        "sonnet",
        "opus",
        "opus",
    ]
    config = _recorded_config(root)
    assert config["orchestrator"] == "opus"
    assert config["available"] == LADDER


def test_init_auditor_opt_in_pins_the_auditor_and_records_it(tmp_path):
    root = _make_project(tmp_path)
    assert _load_init().main(["--project-root", str(root), "--auditor", "fable"]) == 0
    assert _agent_model(root, "k_auditor") == "fable"
    assert _agent_model(root, "k_reasoner") == "opus"
    config = _recorded_config(root)
    assert config["auditor_opt_in"] == "fable"
    assert config["binding"]["auditor"] == "fable"
    assert config["available"] == LADDER
    # Without the flag there is no opt-in.
    assert _load_init().main(["--project-root", str(root)]) == 0
    assert _recorded_config(root)["auditor_opt_in"] is None
    assert _agent_model(root, "k_auditor") == "opus"


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (
            ["--available", "haiku,sonnet,opus", "--auditor", "fable"],
            "--auditor fable must also be listed in --available",
        ),
        (["--auditor", "mystery"], "--auditor mystery is not a rung of the anthropic ladder"),
        (["--available", "opus,sonnet,haiku,fable"], "--available opus,sonnet,haiku,fable is out of order"),
    ],
)
def test_init_refuses_a_bad_ladder_or_auditor_in_one_line_and_writes_nothing(tmp_path, capsys, argv, message):
    root = _make_project(tmp_path)
    assert _load_init().main(["--project-root", str(root), *argv]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith(f"error: {message}")
    assert len(captured.err.splitlines()) == 1
    assert not (root / ".claude").exists()


def test_init_binds_the_openai_ladder_for_the_openai_vendor(tmp_path):
    root = _make_project(tmp_path)
    assert _load_init().main(["--project-root", str(root), "--vendor", "openai", "--auditor", "astra"]) == 0
    assert [_agent_model(root, agent) for agent in ("k_explorer", "k_implementer", "k_reasoner", "k_auditor")] == [
        "luna",
        "terra",
        "sol",
        "astra",
    ]
    assert _recorded_config(root)["available"] == ["luna", "terra", "sol"]


def test_the_shipped_ladder_data_is_well_formed():
    for vendor in ("anthropic", "openai"):
        rungs = REGISTRY[vendor]["harness_rungs"]
        assert rungs and len(set(rungs)) == len(rungs)
        assert set(REGISTRY[vendor]["auditor_only_rungs"]).isdisjoint(rungs)


# --------------------------------------------------------------------------------------
# ADR-0024/D16: aliases resolve locally to concrete ids; `default` is the carrier's own model
# --------------------------------------------------------------------------------------

_ALIAS_REGISTRY = {
    "providers": {
        "codex": {
            "operation": "review",
            "model_flag": "--model {model}",
            "family": "gpt",
            "models": ["luna", "terra", "sol"],
            "aliases": True,
            "catalog": {"file": "~/.codex/models_cache.json", "format": "codex-models-cache"},
        },
        "claude": {"operation": "review", "model_flag": "--model {model}", "family": "claude", "models": ["opus"]},
    },
    "second_opinion_policy": {"ladder": ["codex:default", "claude"], "model_rule": "max"},
}

_HOST_SLUGS = [
    ("gpt-6.1-sol", "list", 0),
    ("gpt-6.1-terra", "list", 1),
    ("gpt-6-astra", "list", 3),
    ("gpt-6-sol", "list", 4),
    ("gpt-reserve", "hide", 4),
    ("gpt-6-luna", "list", 5),
    ("gpt-5.6-sol", "list", 6),
    ("gpt-5.6-terra", "list", 7),
    ("gpt-5.6-luna", "list", 8),
    ("codex-auto-review", "hide", 43),
]


def _catalog_text(slugs=_HOST_SLUGS, **top) -> str:
    models = [{"slug": slug, "visibility": visibility, "priority": priority} for slug, visibility, priority in slugs]
    return json.dumps({"client_version": "0.164.0", **top, "models": models})


def test_the_host_catalog_maps_each_alias_to_its_highest_version():
    catalog = routing.parse_catalog(_catalog_text(), "codex-models-cache")

    assert catalog.client == "0.164.0"
    assert routing.catalog_aliases(catalog, ["luna", "terra", "sol"]) == {
        "luna": "gpt-6-luna",
        "terra": "gpt-6.1-terra",
        "sol": "gpt-6.1-sol",
    }


def test_a_catalog_ignores_hidden_and_unversioned_slugs_and_leaves_an_unmatched_alias_unmapped():
    catalog = routing.parse_catalog(_catalog_text(), "codex-models-cache")

    assert {model.slug for model in catalog.models} == {
        "gpt-6.1-sol",
        "gpt-6.1-terra",
        "gpt-6-astra",
        "gpt-6-sol",
        "gpt-6-luna",
        "gpt-5.6-sol",
        "gpt-5.6-terra",
        "gpt-5.6-luna",
    }
    assert routing.catalog_aliases(catalog, ["sol", "nova"]) == {"sol": "gpt-6.1-sol"}


def test_a_version_tie_goes_to_the_lowest_priority_then_to_the_first_listed():
    slugs = [
        ("gpt-6-sol", "list", 9),
        ("acme-6-sol", "list", 2),
        ("zed-6-sol", "list", 2),
        ("gpt-6-luna", "list", None),
    ]
    catalog = routing.parse_catalog(_catalog_text(slugs), "codex-models-cache")

    assert routing.catalog_aliases(catalog, ["sol", "luna"]) == {"sol": "acme-6-sol", "luna": "gpt-6-luna"}


def test_a_longer_version_outranks_its_prefix():
    catalog = routing.parse_catalog(
        _catalog_text([("gpt-6-sol", "list", 0), ("gpt-6.0.1-sol", "list", 5)]), "codex-models-cache"
    )

    assert routing.catalog_aliases(catalog, ["sol"]) == {"sol": "gpt-6.0.1-sol"}


@pytest.mark.parametrize(
    ("text", "catalog_format", "reason"),
    [
        ("{}", "nope", "format 'nope' is not one of: codex-models-cache"),
        ("not json", "codex-models-cache", "is not valid JSON"),
        ("[]", "codex-models-cache", "holds no `models` list"),
        ('{"models": 3}', "codex-models-cache", "holds no `models` list"),
    ],
)
def test_a_catalog_that_cannot_be_read_raises_the_reason(text, catalog_format, reason):
    with pytest.raises(ValueError) as caught:
        routing.parse_catalog(text, catalog_format)

    assert caught.value.args[0] == reason


def test_expand_home_takes_only_a_leading_tilde():
    assert routing.expand_home("~/.codex/m.json", "/home/a") == "/home/a/.codex/m.json"
    assert routing.expand_home("~", "/home/a/") == "/home/a"
    assert routing.expand_home("~/x", "/") == "/x"
    assert routing.expand_home("~bob/x", "/home/a") == "~bob/x"
    assert routing.expand_home("/abs/~/x", "/home/a") == "/abs/~/x"


def _stored(**aliases: str) -> dict:
    return {"codex": routing.ProviderAliases("src", None, dict(aliases))}


def test_an_alias_resolves_to_the_stored_concrete_id():
    stored = _stored(sol="gpt-6.1-sol")

    assert routing.resolve_opinion_model(_ALIAS_REGISTRY, stored, "codex", "sol", None) == "gpt-6.1-sol"


def test_a_concrete_id_and_the_default_pass_through_unchanged():
    assert routing.resolve_opinion_model(_ALIAS_REGISTRY, {}, "codex", "gpt-6.1-sol", None) == "gpt-6.1-sol"
    assert routing.resolve_opinion_model(_ALIAS_REGISTRY, {}, "codex", None, None) is None


def test_a_row_without_aliases_never_resolves_anything():
    assert routing.resolve_opinion_model(_ALIAS_REGISTRY, {}, "claude", "opus", None) == "opus"


def test_an_alias_without_a_mapping_is_refused_naming_the_refresh():
    with pytest.raises(routing.UnresolvedAliasError) as caught:
        routing.resolve_opinion_model(_ALIAS_REGISTRY, _stored(luna="gpt-6-luna"), "codex", "sol", None)

    message = caught.value.args[0]
    assert "'sol'" in message
    assert "_aitna/.local/model-aliases.json" in message
    assert "akmon tool model_routing/models --refresh --provider codex" in message
    assert isinstance(caught.value, ValueError)


def test_the_resolved_aliases_file_round_trips_and_a_missing_one_is_empty(tmp_path):
    assert routing.read_model_aliases(tmp_path) == {}
    stored = {"codex": routing.ProviderAliases("~/x (codex-models-cache)", "0.164.0", {"sol": "gpt-6.1-sol"})}
    path = routing.local_aliases_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text(routing.model_aliases_document(stored), encoding="utf-8")

    assert routing.read_model_aliases(tmp_path) == stored
    assert json.loads(path.read_text(encoding="utf-8")) == {
        "codex": {"source": "~/x (codex-models-cache)", "client": "0.164.0", "aliases": {"sol": "gpt-6.1-sol"}}
    }
    assert path.read_text(encoding="utf-8").endswith("}\n")


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        '{"codex": 1}',
        '{"codex": {"source": "s", "client": 3, "aliases": {}}}',
        '{"codex": {"source": "s", "client": null, "aliases": {"sol": 1}}}',
    ],
)
def test_a_resolved_aliases_file_of_the_wrong_shape_is_refused_naming_it(tmp_path, text):
    path = routing.local_aliases_path(tmp_path)
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")

    with pytest.raises(ValueError, match=r"_aitna/.local/model-aliases\.json"):
        routing.read_model_aliases(tmp_path)


def test_the_default_token_drops_the_pin_and_no_pin_keeps_the_strongest_model():
    assert routing.opinion_pick(_ALIAS_REGISTRY, "codex", "default", None) == (None, None)
    assert routing.opinion_pick(_ALIAS_REGISTRY, "codex", None, None) == ("sol", None)
    assert routing.opinion_pick(_ALIAS_REGISTRY, "codex", "gpt-6.1-sol", None) == ("gpt-6.1-sol", None)


def test_a_ladder_entry_with_the_default_token_is_found():
    assert routing.ladder_pins_default(_ALIAS_REGISTRY, "codex") is True
    assert routing.ladder_pins_default(_ALIAS_REGISTRY, "claude") is False


def test_a_default_ladder_entry_walks_to_a_target_with_no_pin(monkeypatch):
    monkeypatch.setattr(routing, "carrier_present", lambda registry, provider, project_root: True)
    session = routing.SecondOpinionSession("claude", "claude", "opus")

    chain = routing.opinion_chain(_ALIAS_REGISTRY, session, None)

    assert [(target.provider, target.model) for target in chain] == [("codex", None)]


# --------------------------------------------------------------------------------------
# ADR-0024/D17: a reasoning effort is a parameter of the model, `model@effort`
# --------------------------------------------------------------------------------------

_EFFORT_REGISTRY = {
    "providers": {
        "claude": {
            "operation": "review",
            "model_flag": "--model {model}",
            "family": "claude",
            "models": ["haiku", "sonnet", "opus", "opus@high"],
            "efforts": {"flag": "--effort {effort}", "levels": ["low", "medium", "high"]},
        },
        "codex": {
            "operation": "review",
            "model_flag": "--model {model}",
            "family": "gpt",
            "models": ["luna", "terra", "sol"],
            "aliases": True,
            "efforts": {"flag": "-c model_reasoning_effort={effort}", "levels": ["low", "high"]},
        },
        "qwen": {"operation": "review", "model_flag": "-m {model}", "family": "qwen", "models": []},
        "mine": {
            "argv": ["mine", "-m", "{model}"],
            "family": "llama",
            "models": ["m1", "m1@max"],
            "efforts": {"flag": "--think {effort}", "levels": ["high", "max"]},
        },
    },
    "second_opinion_policy": {"ladder": ["claude:opus@high", "mine", "qwen"], "model_rule": "max"},
}


def test_an_effort_a_row_lists_is_accepted_and_none_is_always_accepted():
    routing.check_effort(_EFFORT_REGISTRY, "claude", "high", None)
    routing.check_effort(_EFFORT_REGISTRY, "qwen", None, None)


def test_an_effort_on_a_carrier_with_no_efforts_is_refused_naming_the_carrier():
    with pytest.raises(routing.EffortError) as caught:
        routing.check_effort(_EFFORT_REGISTRY, "qwen", "high", None)

    message = caught.value.args[0]
    assert message.startswith("provider 'qwen' declares no `efforts`, so the effort 'high' cannot be sent to it")
    assert "providers.qwen.efforts" in message
    assert isinstance(caught.value, ValueError)


def test_a_level_outside_the_rows_levels_is_refused_naming_the_accepted_ones():
    with pytest.raises(routing.EffortError) as caught:
        routing.check_effort(_EFFORT_REGISTRY, "claude", "max", None)

    assert (
        caught.value.args[0] == "provider 'claude' does not accept the effort 'max'; its levels are: low, medium, high"
    )


@pytest.mark.parametrize(
    ("pinned", "expected"),
    [
        (None, ("opus", "high")),
        ("sonnet", ("sonnet", None)),
        ("sonnet@low", ("sonnet", "low")),
        ("default", (None, None)),
        ("default@high", (None, "high")),
        ("@low", ("opus", "low")),
    ],
)
def test_a_pick_returns_the_model_and_its_effort(pinned, expected):
    assert routing.opinion_pick(_EFFORT_REGISTRY, "claude", pinned, None) == expected


def test_the_strongest_declared_entry_carries_its_own_effort():
    assert routing.opinion_pick(_EFFORT_REGISTRY, "mine", None, None) == ("m1", "max")


def test_a_pick_refuses_an_effort_the_carrier_cannot_take():
    with pytest.raises(routing.EffortError):
        routing.opinion_pick(_EFFORT_REGISTRY, "qwen", "q@high", None)
    with pytest.raises(routing.EffortError):
        routing.opinion_pick(_EFFORT_REGISTRY, "claude", "opus@max", None)


def test_a_harness_command_appends_the_effort_flag_after_the_model_flag():
    command = routing.opinion_command(
        _EFFORT_REGISTRY, "claude", None, routing.OpinionRun(model="opus", effort="high", prompt="p")
    )

    assert command == ["claude", "-p", "--output-format", "text", "--model", "opus", "--effort", "high", "p"]


def test_an_effort_without_a_model_sends_only_the_level():
    command = routing.opinion_command(_EFFORT_REGISTRY, "codex", None, routing.OpinionRun(effort="high", prompt="p"))

    assert command == ["codex", "exec", "-c", "model_reasoning_effort=high", "p"]


def test_a_declared_argv_row_takes_the_effort_flag_after_its_argv():
    command = routing.opinion_command(
        _EFFORT_REGISTRY, "mine", None, routing.OpinionRun(model="m1", effort="max", prompt="p")
    )

    assert command == ["mine", "-m", "m1", "--think", "max", "p"]


def test_no_effort_leaves_the_command_as_it_was():
    command = routing.opinion_command(_EFFORT_REGISTRY, "claude", None, routing.OpinionRun(model="opus", prompt="p"))

    assert command == ["claude", "-p", "--output-format", "text", "--model", "opus", "p"]


def test_a_command_refuses_an_effort_the_row_does_not_take():
    with pytest.raises(routing.EffortError):
        routing.opinion_command(
            _EFFORT_REGISTRY, "qwen", None, routing.OpinionRun(model="q", effort="high", prompt="p")
        )


def test_an_alias_is_a_model_whatever_effort_follows_it():
    assert routing.is_model_alias(_EFFORT_REGISTRY, "codex", "sol", None) is True
    registry = {"providers": {"codex": {"aliases": True, "models": ["luna", "sol@high"]}}}
    assert routing.is_model_alias(registry, "codex", "sol", None) is True
    assert routing.is_model_alias(registry, "codex", "sol@high", None) is False


def test_the_walk_carries_the_effort_of_a_ladder_entry_into_its_target(monkeypatch):
    monkeypatch.setattr(routing, "carrier_present", lambda registry, provider, project_root: True)
    session = routing.SecondOpinionSession("qwen", "qwen", "q")

    chain = routing.opinion_chain(_EFFORT_REGISTRY, session, None)

    assert chain == (
        routing.SecondOpinionTarget("claude", "opus", "claude", "high"),
        routing.SecondOpinionTarget("mine", "m1", "llama", "max"),
    )


def test_the_same_model_at_another_effort_is_still_the_same_model(monkeypatch):
    monkeypatch.setattr(routing, "carrier_present", lambda registry, provider, project_root: True)
    registry = {
        "providers": {
            "alpha": {"argv": ["a", "{model}"], "family": "qwen", "models": [], "efforts": _EFFORT_ROW},
            "beta": {"argv": ["b", "{model}"], "family": "llama", "models": [], "efforts": _EFFORT_ROW},
        },
        "second_opinion_policy": {"ladder": ["alpha:m@low", "beta:m@high"], "model_rule": "max"},
    }

    chain = routing.opinion_chain(registry, routing.SecondOpinionSession("gamma", "gpt", "z"), None)

    assert [(t.provider, t.model, t.effort) for t in chain] == [("alpha", "m", "low")]
    assert ("beta", "same model as alpha") in routing.opinion_skips(
        registry, routing.SecondOpinionSession("gamma", "gpt", "z"), None
    )


_EFFORT_ROW = {"flag": "--e {effort}", "levels": ["low", "high"]}


def test_a_ladder_entry_with_a_bad_effort_is_refused_even_on_the_sessions_own_carrier(monkeypatch):
    monkeypatch.setattr(routing, "carrier_present", lambda registry, provider, project_root: True)
    registry = {**_EFFORT_REGISTRY, "second_opinion_policy": {"ladder": ["qwen:q@high"], "model_rule": "max"}}

    with pytest.raises(routing.EffortError):
        routing.opinion_chain(registry, routing.SecondOpinionSession("qwen", "qwen", "q"), None)


def test_the_last_resort_compares_the_model_of_an_entry_not_its_effort():
    session = routing.SecondOpinionSession("claude", "claude", "opus")

    target = routing.opinion_last_resort(_EFFORT_REGISTRY, session, None)

    assert (target.model, target.effort) == ("sonnet", None)


def test_a_default_ladder_entry_may_carry_an_effort(monkeypatch):
    monkeypatch.setattr(routing, "carrier_present", lambda registry, provider, project_root: True)
    registry = {**_EFFORT_REGISTRY, "second_opinion_policy": {"ladder": ["codex:default@high"], "model_rule": "max"}}

    chain = routing.opinion_chain(registry, routing.SecondOpinionSession("claude", "claude", "x"), None)

    assert chain == (routing.SecondOpinionTarget("codex", None, "gpt", "high"),)
    assert routing.ladder_pins_default(registry, "codex") is True


def test_the_shipped_codex_effort_flag_keeps_its_quotes_inside_one_argv_element():
    """M188: codex takes the level as a config value, ``-c model_reasoning_effort="high"`` — the quotes are literal."""
    command = routing.opinion_command(
        REGISTRY, "codex", None, routing.OpinionRun(model="gpt-6.1-sol", effort="high", prompt="p")
    )

    assert command == ["codex", "exec", "--model", "gpt-6.1-sol", "-c", 'model_reasoning_effort="high"', "p"]


def test_the_shipped_effort_rows_are_the_measured_ones():
    """M188: claude, codex and pi ship ``efforts``; opencode (per-model variants) and qwen (no flag) ship none."""
    rows = routing.providers(REGISTRY)

    assert rows["claude"]["efforts"] == {
        "flag": "--effort {effort}",
        "levels": ["low", "medium", "high", "xhigh", "max"],
    }
    assert rows["codex"]["efforts"]["levels"] == ["low", "medium", "high", "xhigh", "max"]
    assert rows["pi"]["efforts"] == {
        "flag": "--thinking {effort}",
        "levels": ["off", "minimal", "low", "medium", "high", "xhigh", "max"],
    }
    assert "efforts" not in rows["opencode"]
    assert "efforts" not in rows["qwen"]


def test_a_shipped_carrier_refuses_a_level_it_does_not_list():
    with pytest.raises(routing.EffortError, match="its levels are: low, medium, high, xhigh, max"):
        routing.opinion_command(REGISTRY, "codex", None, routing.OpinionRun(effort="ultra", prompt="p"))
    with pytest.raises(routing.EffortError, match="declares no `efforts`"):
        routing.opinion_command(REGISTRY, "opencode", None, routing.OpinionRun(effort="high", prompt="p"))


def test_an_unresolved_alias_names_the_aliases_file_under_the_declared_dev_root(tmp_path):
    (tmp_path / ".aitna-root").write_text("tools/ai\n", encoding="utf-8")

    with pytest.raises(routing.UnresolvedAliasError) as caught:
        routing.resolve_opinion_model(_ALIAS_REGISTRY, {}, "codex", "sol", tmp_path)

    assert "tools/ai/.local/model-aliases.json" in caught.value.args[0]
    assert "_aitna" not in caught.value.args[0]


def test_models_refresh_with_no_project_root_refuses_and_writes_nothing(tmp_path):
    """ADR 0022 D09: the resolved aliases are a file of the local layer, and with no project root there is none."""
    if project_roots.locate_project_root(tmp_path) is not None:
        pytest.skip("the temporary directory sits under a project root")
    home = tmp_path / "home"
    home.mkdir()
    workdir = tmp_path / "work"
    workdir.mkdir()

    result = subprocess.run(
        [sys.executable, str(_ROUTING_DIR / "models.py"), "--refresh"],
        cwd=workdir,
        env={"HOME": str(home), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert "no project root" in result.stderr
    assert result.stdout == ""
    assert sorted(path.name for path in tmp_path.iterdir()) == ["home", "work"]
    assert list(workdir.iterdir()) == []
    assert list(home.iterdir()) == []
