"""Unit tests for the dispatch tool (``tools/model_routing/dispatch.py``).

The module is the spec of its JavaScript twin: the same input gives the same answer on both
sides (ADR 0020 D01). These build throwaway project trees under ``tmp_path``; nothing touches
the real repository.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

_AKMON = next(
    parent for parent in Path(__file__).resolve().parents if (parent / "hooks").is_dir() and (parent / "bin").is_dir()
)
_ROUTING_DIR = _AKMON / "tools" / "model_routing"
if str(_ROUTING_DIR) not in sys.path:
    sys.path.insert(0, str(_ROUTING_DIR))

import dispatch  # noqa: E402
import routing  # noqa: E402
import second_opinion  # noqa: E402

REGISTRY = json.loads((_ROUTING_DIR / "registry.json").read_text(encoding="utf-8"))


def _shipped() -> list[dispatch.Dispatch]:
    """The shipped declarations, read without a project: the shipped layer alone."""
    return dispatch.read_dispatches(_AKMON, None)


def _score_row(**overrides: object) -> dict[str, object]:
    """One passing score row of a profile ledger, as the runner writes it."""
    row: dict[str, object] = {
        "target": "codex",
        "model": "sol",
        "cases_sha": "deadbeef",
        "sufficient": True,
        "failed": [],
        "metrics": {"pass_rate": 0.8},
    }
    row.update(overrides)
    return row


def _bare_project(tmp_path: Path) -> Path:
    """A project root with nothing declared: the shipped registry and declarations apply."""
    root = tmp_path / "bare"
    root.mkdir()
    (root / "AGENTS.md").write_text("# project\n", encoding="utf-8")
    return root


def _select_explicit_argv(root: Path, target: str, *extra: str) -> list[str]:
    """The command line of ``dispatch select --mode explicit`` for ``target``."""
    argv = ["--project-root", str(root), "select", "--operation", "review", "--mode", "explicit"]
    return [*argv, "--explicit", target, *extra]


def _project(tmp_path: Path, **layers: str) -> Path:
    """A throwaway project tree; a layer's name is its path under the dev layer."""
    root = tmp_path / "project"
    for name, document in layers.items():
        path = root / "_aitna" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(json.loads(document)), encoding="utf-8")
    return root


def test_the_shipped_declarations_are_listed_with_their_constraints():
    lines = dispatch.list_lines(_shipped())
    assert lines == [
        "review-codex-auditor review auditor codex:sol write=false data=public,internal recipient=local,team",
        "explore-claude-sonnet explore-search explorer claude:sonnet write=false data=public recipient=local",
    ]


def test_the_list_filters_by_operation():
    lines = dispatch.list_lines(_shipped(), operation="review")
    assert len(lines) == 1
    assert lines[0].startswith("review-codex-auditor ")


def test_the_mode_off_leaves_the_carrier_to_the_session():
    selection = dispatch.select(_shipped(), dispatch.Request(operation="review"), REGISTRY)
    assert selection.status == "off"
    assert selection.dispatch is None


def test_the_named_dispatch_is_chosen():
    request = dispatch.Request(operation="review", mode="named", dispatch_id="review-codex-auditor")
    selection = dispatch.select(_shipped(), request, REGISTRY)
    assert selection.status == "ok"
    assert selection.dispatch is not None
    assert selection.dispatch.target() == "codex:sol"


def test_an_unknown_id_is_refused_in_one_line():
    request = dispatch.Request(operation="review", mode="named", dispatch_id="nope")
    selection = dispatch.select(_shipped(), request, REGISTRY)
    assert selection.status == "refused"
    assert selection.reason == ("no dispatch 'nope'; the dispatches that fit 'review' are: review-codex-auditor")


def test_a_dispatch_of_another_operation_is_refused():
    request = dispatch.Request(operation="review", mode="named", dispatch_id="explore-claude-sonnet")
    selection = dispatch.select(_shipped(), request, REGISTRY)
    assert selection.status == "refused"
    assert selection.reason == ("dispatch 'explore-claude-sonnet' serves the operation 'explore-search', not 'review'")


def test_the_explicit_pair_is_accepted():
    request = dispatch.Request(operation="review", mode="explicit", explicit="codex:sol@high")
    selection = dispatch.select(_shipped(), request, REGISTRY)
    assert selection.status == "ok"
    assert selection.dispatch is not None
    assert selection.dispatch.target() == "codex:sol@high"


def test_explicit_effort_refused_like_second_opinion(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    root = _bare_project(tmp_path)
    request = dispatch.Request(operation="review", mode="explicit", explicit="codex:sol@bogus")
    selection = dispatch.select(_shipped(), request, REGISTRY, project_root=root)
    assert selection.status == "invalid-target"
    assert dispatch.main(_select_explicit_argv(root, "codex:sol@bogus")) == 2
    dispatch_line = capsys.readouterr().err.strip()
    pack = tmp_path / "pack.md"
    pack.write_text("material", encoding="utf-8")
    opinion_argv = ["--project-root", str(root), "--session-provider", "claude", "--provider", "codex:sol@bogus"]
    opinion_argv += ["--dry-run", "--gate", "code-verify", "--gate-pack", str(pack)]
    assert second_opinion.main(opinion_argv) == 2
    opinion_line = capsys.readouterr().err.strip()
    assert dispatch_line.removeprefix("dispatch: ") == opinion_line.removeprefix("second-opinion: ")
    assert dispatch_line.removeprefix("dispatch: ") == selection.reason
    assert "does not accept the effort 'bogus'" in selection.reason


def test_default_token_accepted(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    root = _bare_project(tmp_path)
    request = dispatch.Request(operation="review", mode="explicit", explicit="codex:default@high")
    selection = dispatch.select(_shipped(), request, REGISTRY, project_root=root)
    assert selection.status == "ok"
    assert selection.dispatch is not None
    assert selection.dispatch.target() == "codex:default@high"
    assert dispatch.main(_select_explicit_argv(root, "codex:default@high", "--dry-run")) == 0
    command = capsys.readouterr().out.splitlines()[-1].split()
    assert "--model" not in command
    assert command[-1] == 'model_reasoning_effort="high"'


def test_local_overlay_model_resolves(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    root = _bare_project(tmp_path)
    overlay = routing.local_overlay_path(root)
    overlay.parent.mkdir(parents=True, exist_ok=True)
    overlay.write_text(json.dumps({"providers": {"pi": {"models": ["acme-1"]}}}), encoding="utf-8")
    registry = routing.load_registry(_AKMON, root)
    request = dispatch.Request(operation="review", mode="explicit", explicit="pi:acme-1@high")
    selection = dispatch.select(_shipped(), request, registry, project_root=root)
    assert selection.status == "ok"
    assert dispatch.main(_select_explicit_argv(root, "pi:acme-1@high", "--dry-run")) == 0
    command = capsys.readouterr().out.splitlines()[-1]
    assert command.endswith("--model acme-1 --thinking high")


def test_invalid_declared_target_reported(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    root = _project(
        tmp_path,
        **{
            ".local/dispatches.json": json.dumps(
                {
                    "dispatches": [
                        {
                            "id": "review-bogus",
                            "operation": "review",
                            "role": "auditor",
                            "carrier": "codex",
                            "model": "sol",
                            "effort": "bogus",
                        }
                    ]
                }
            )
        },
    )
    (root / "AGENTS.md").write_text("# project\n", encoding="utf-8")
    registry = routing.load_registry(_AKMON, root)
    dispatches = dispatch.validated(dispatch.read_dispatches(_AKMON, root), registry, root)
    invalid = next(entry for entry in dispatches if entry.id == "review-bogus")
    assert "does not accept the effort 'bogus'" in invalid.problem
    request = dispatch.Request(operation="review", mode="named", dispatch_id="review-bogus")
    selection = dispatch.select(dispatches, request, registry, project_root=root)
    assert selection.status == "refused"
    assert "is invalid" in selection.reason
    assert dispatch.main(["--project-root", str(root), "list"]) == 0
    listed = next(line for line in capsys.readouterr().out.splitlines() if line.startswith("review-bogus"))
    assert listed.startswith("review-bogus review auditor invalid ")
    assert str(root) in listed
    assert "does not accept the effort 'bogus'" in listed


def test_auto_without_a_fresh_row_is_a_typed_no_route():
    request = dispatch.Request(operation="review", mode="auto", cases_sha="deadbeef")
    selection = dispatch.select(_shipped(), request, REGISTRY, [])
    assert selection.status == "no-route"
    assert selection.reason == "no passing score row for codex:sol on case set deadbeef"


def test_auto_with_a_passing_row_chooses_the_dispatch():
    request = dispatch.Request(operation="review", mode="auto", cases_sha="deadbeef")
    selection = dispatch.select(_shipped(), request, REGISTRY, [_score_row()])
    assert selection.status == "ok"
    assert selection.dispatch is not None
    assert selection.dispatch.id == "review-codex-auditor"


def test_a_stale_row_leaves_the_dispatch_ineligible():
    request = dispatch.Request(operation="review", mode="auto", cases_sha="deadbeef")
    selection = dispatch.select(_shipped(), request, REGISTRY, [_score_row(cases_sha="other")])
    assert selection.status == "no-route"
    assert selection.reason == "no passing score row for codex:sol on case set deadbeef"


def test_a_failed_row_is_no_passing_row():
    request = dispatch.Request(operation="review", mode="auto", cases_sha="deadbeef")
    selection = dispatch.select(_shipped(), request, REGISTRY, [_score_row(failed=["items_scored"])])
    assert selection.status == "no-route"


def test_a_read_only_dispatch_refuses_a_write_request():
    request = dispatch.Request(operation="review", mode="named", dispatch_id="review-codex-auditor", write=True)
    selection = dispatch.select(_shipped(), request, REGISTRY)
    assert selection.status == "refused"
    assert selection.reason == "dispatch 'review-codex-auditor' is read-only and the request may write"


def test_the_data_class_is_checked():
    request = dispatch.Request(
        operation="review", mode="named", dispatch_id="review-codex-auditor", data_class="secret"
    )
    selection = dispatch.select(_shipped(), request, REGISTRY)
    assert selection.status == "refused"
    assert selection.reason == (
        "dispatch 'review-codex-auditor' may not carry the data class 'secret' (it may carry public, internal)"
    )


def test_the_recipient_class_is_checked():
    request = dispatch.Request(
        operation="review", mode="named", dispatch_id="review-codex-auditor", recipient_class="outside"
    )
    selection = dispatch.select(_shipped(), request, REGISTRY)
    assert selection.status == "refused"
    assert selection.reason == (
        "dispatch 'review-codex-auditor' may not hand its result to 'outside' (it may hand to local, team)"
    )


def test_the_strongest_layer_wins_for_an_operation_and_a_role(tmp_path: Path):
    root = _project(
        tmp_path,
        **{
            ".local/dispatches.json": json.dumps(
                {
                    "dispatches": [
                        {
                            "id": "review-local",
                            "operation": "review",
                            "role": "auditor",
                            "carrier": "claude",
                            "model": "opus",
                            "write": False,
                            "data_classes": ["public"],
                            "recipient_classes": ["local"],
                        }
                    ]
                }
            )
        },
    )
    dispatches = dispatch.read_dispatches(_AKMON, root)
    assert [entry.id for entry in dispatches] == ["review-local", "explore-claude-sonnet"]


def test_the_project_overlay_declares_dispatches(tmp_path: Path):
    root = _project(
        tmp_path,
        **{
            "model-routing.json": json.dumps(
                {
                    "dispatches": [
                        {
                            "id": "review-project",
                            "operation": "review",
                            "role": "auditor",
                            "carrier": "claude",
                            "model": "opus",
                        }
                    ]
                }
            )
        },
    )
    dispatches = dispatch.read_dispatches(_AKMON, root)
    assert [entry.id for entry in dispatches] == ["review-project", "explore-claude-sonnet"]


def test_a_declaration_without_a_field_is_an_error(tmp_path: Path):
    root = _project(
        tmp_path,
        **{".local/dispatches.json": json.dumps({"dispatches": [{"id": "broken", "operation": "review"}]})},
    )
    with pytest.raises(dispatch.DispatchError) as failure:
        dispatch.read_dispatches(_AKMON, root)
    assert "needs a 'role'" in str(failure.value)


def test_the_score_rows_are_read_from_a_ledger(tmp_path: Path):
    ledger = tmp_path / "ledger.jsonl"
    ledger.write_text(json.dumps(_score_row()) + "\n\n" + "not json\n", encoding="utf-8")
    rows = dispatch.read_score_rows(ledger)
    assert len(rows) == 1
    assert rows[0]["model"] == "sol"
