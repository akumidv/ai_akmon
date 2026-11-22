"""The ``carrier:model@effort`` target grammar (A85): ``common/model_ref.py``, twin of its node:test."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from common import model_ref
from common.model_ref import split_model_effort, split_opinion_entry


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (None, (None, None)),
        ("", (None, None)),
        ("sol", ("sol", None)),
        ("sol@high", ("sol", "high")),
        ("acme/qwen3.8-27b-max", ("acme/qwen3.8-27b-max", None)),
        ("a/b@c@d", ("a/b@c", "d")),
        ("default@high", ("default", "high")),
        ("@high", (None, "high")),
        ("m@", ("m", "")),
    ],
)
def test_a_model_splits_at_its_last_at_sign_into_the_model_and_the_effort(text, expected):
    assert split_model_effort(text) == expected


@pytest.mark.parametrize(
    ("entry", "expected"),
    [
        ("claude", ("claude", None)),
        ("claude:opus", ("claude", "opus")),
        ("opencode:anthropic/claude-sonnet-4", ("opencode", "anthropic/claude-sonnet-4")),
        ("opencode:qwen3:8b", ("opencode", "qwen3:8b")),
        ("claude:", ("claude", None)),
    ],
)
def test_a_ladder_entry_splits_on_the_first_colon(entry, expected):
    assert split_opinion_entry(entry) == expected


def test_the_two_splits_compose_into_the_whole_grammar():
    carrier, pinned = split_opinion_entry("opencode:anthropic/claude-sonnet-4@high")
    assert (carrier, split_model_effort(pinned)) == ("opencode", ("anthropic/claude-sonnet-4", "high"))


def test_the_module_imports_only_the_standard_library_and_does_work_at_no_import():
    """The python-stdlib profile: verify imports it, so it can import nothing of the project."""
    tree = ast.parse(Path(model_ref.__file__).read_text(encoding="utf-8"))
    imported = [node for node in tree.body if isinstance(node, ast.Import | ast.ImportFrom)]
    assert [node.module for node in imported if isinstance(node, ast.ImportFrom)] == ["__future__"]
    assert not [node for node in imported if isinstance(node, ast.Import)]
    assert all(isinstance(node, ast.Import | ast.ImportFrom | ast.FunctionDef | ast.Expr) for node in tree.body)
