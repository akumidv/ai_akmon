"""A94.1: ``tools/tasks/task_check.py`` — one test per scenario of the specification's R2."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_TOOLS = Path(__file__).resolve().parents[2] / "tools"
for _entry in (_TOOLS, _TOOLS / "park", _TOOLS / "tasks"):
    if str(_entry) not in sys.path:
        sys.path.insert(0, str(_entry))

import brief  # noqa: E402
import spec as spec_tool  # noqa: E402
import task_check  # noqa: E402
import task_model  # noqa: E402

TEXTS = task_check.contract_texts()

BRIEF_SECTIONS = {
    "Goal": "Build the tool.",
    "Sources": "- `docs/design/d.md@abc1234` — design\n- docs/adr/a.md § D14 — accepted",
    "Scope": "Checkpoint: meta/.ergon/A1-x/sessions/s1.md\nOwns tools/x.py.",
    "Out of scope": "The hook.",
    "Working shape": "H: it is fast · bar: 1s",
    "Decided": "- D-A a → ADR 1/D1",
    "Open": "- D-X: which format — the owner — keep the old one until answered",
    "Do": "1. Write it.\n2. Test it.",
    "Done when": "- R1.1, R1.2\n- `uv run pytest -q → exit 0`",
    "Report": "As the report contract.",
}
TASK_SECTIONS = {
    "Goal": "Build the tool.",
    "Scope": "Owns tools/x.py.",
    "Done when": "- `uv run pytest -q → exit 0`",
}
SPEC_TEXT = (
    "# Spec\n\n> **Stage: accepted.**\n\n### R1-rule-1 — the thing · ADDED · A1.1\n\n"
    "- **R1.1 — it works.** Test: `unit t.py::test_a`.\n"
)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "docs" / "adr").mkdir(parents=True)
    (tmp_path / "docs" / "design").mkdir()
    (tmp_path / "docs" / "adr" / "a.md").write_text("adr\n", encoding="utf-8")
    (tmp_path / "docs" / "design" / "d.md").write_text("design\n", encoding="utf-8")
    return tmp_path


def _task_with(**extra: str) -> dict[str, str]:
    """``TASK_SECTIONS`` with the named sections added, in the contract's order."""
    added = {name.replace("_", " "): body for name, body in extra.items()}
    order = task_check.contract_texts()["contract_sections"]
    merged = {**TASK_SECTIONS, **added}
    return {name: merged[name] for name in order if name in merged}


def _sections(sections: dict[str, str]) -> tuple[task_model.Section, ...]:
    document = "# Doc\n\n" + "\n\n".join(f"## {name}\n\n{body}" for name, body in sections.items()) + "\n"
    return task_model.parse_sections(document)


def _problems(sections: dict[str, str], mode: str, root: Path, spec: spec_tool.Spec | None = None) -> tuple[str, ...]:
    with pytest.raises(task_check.ContractError) as caught:
        task_check.check(_sections(sections), mode, task_check.CheckContext(root, spec), TEXTS)
    return caught.value.problems


def test_task_mode_required(root: Path) -> None:
    assert task_check.check(_sections(TASK_SECTIONS), "task", task_check.CheckContext(root), TEXTS) == ()
    for name in TASK_SECTIONS:
        without = {key: value for key, value in TASK_SECTIONS.items() if key != name}
        problems = _problems(without, "task", root)
        assert len(problems) == 1
        assert name in problems[0]
    # a section a mode does not require may be absent
    assert task_check.check(_sections(TASK_SECTIONS), "task", task_check.CheckContext(root), TEXTS) == ()


def test_brief_mode_parity(root: Path) -> None:
    """Every rule ``brief.py`` checks is the shared check's: the same problems, in the same order."""
    texts = brief._texts()

    def brief_problems(text: str) -> tuple[str, ...]:
        with pytest.raises(brief.BriefError) as caught:
            brief.check_brief(text, root, texts)
        return caught.value.problems

    variants = {
        "no goal": {k: v for k, v in BRIEF_SECTIONS.items() if k != "Goal"},
        "no checkpoint": {**BRIEF_SECTIONS, "Scope": "Owns tools/x.py."},
        "unnumbered do": {**BRIEF_SECTIONS, "Do": "Write it."},
        "open without default": {**BRIEF_SECTIONS, "Open": "- D-X: which format — the owner"},
        "source without status": {**BRIEF_SECTIONS, "Sources": "- docs/adr/a.md § D14"},
        "source missing": {**BRIEF_SECTIONS, "Sources": "- docs/adr/gone.md — accepted"},
        "gate without result": {**BRIEF_SECTIONS, "Done when": "- `uv run pytest`"},
    }
    for name, sections in variants.items():
        document = "# Doc\n\n" + "\n\n".join(f"## {key}\n\n{body}" for key, body in sections.items()) + "\n"
        assert brief_problems(document) == _problems(sections, "brief", root), name
    assert task_check.check(_sections(BRIEF_SECTIONS), "brief", task_check.CheckContext(root), TEXTS) == ()
    assert any("checkpoint" in p for p in _problems({**BRIEF_SECTIONS, "Scope": "Owns tools/x.py."}, "brief", root))
    # the same description without the checkpoint line is a task, not a brief
    assert task_check.check(_sections({**TASK_SECTIONS}), "task", task_check.CheckContext(root), TEXTS) == ()


def test_portable_local_reference(root: Path) -> None:
    plan = root / "meta" / ".ergon" / "A94-task-model" / "PLAN.md"
    plan.parent.mkdir(parents=True)
    plan.write_text("plan\n", encoding="utf-8")
    sections = _task_with(Sources="- `meta/.ergon/A94-task-model/PLAN.md` — read")
    context = task_check.CheckContext(root)
    assert task_check.check(_sections(sections), "task", context, TEXTS) == ()
    problems = _problems(sections, "portable", root)
    assert len(problems) == 1
    assert "meta/.ergon/A94-task-model/PLAN.md" in problems[0]
    absolute = {**TASK_SECTIONS, "Scope": "See /home/dev/notes.md and the checkpoint sessions/s1-checkpoint.md"}
    assert len(_problems(absolute, "portable", root)) == 2
    reachable = _task_with(Sources="- https://example.invalid/pull/1 — read\n- docs/adr/a.md@abc1234 — design")
    assert task_check.check(_sections(reachable), "portable", context, TEXTS) == ()


def test_done_when_ids_resolve(root: Path) -> None:
    spec = spec_tool.parse_spec("docs/design/x.spec.md", SPEC_TEXT)
    sections = {**TASK_SECTIONS, "Done when": "- R9.1\n- `uv run pytest -q → exit 0`"}
    problems = _problems(sections, "task", root, spec)
    assert len(problems) == 1
    assert "R9.1" in problems[0]
    assert "docs/design/x.spec.md" in problems[0]
    held = {**TASK_SECTIONS, "Done when": "- R1, R1.1\n- `uv run pytest -q → exit 0`"}
    assert task_check.check(_sections(held), "task", task_check.CheckContext(root, spec), TEXTS) == ()
    assert len(_problems({**TASK_SECTIONS, "Done when": "- R1.2"}, "task", root, spec)) == 1
    assert len(_problems({**TASK_SECTIONS, "Done when": "- R2"}, "task", root, spec)) == 1


def test_open_needs_default(root: Path) -> None:
    problems = _problems(_task_with(Open="- D-X: which format — the owner"), "task", root)
    assert "D-X" in problems[0]
    assert "what the stage does until it is answered" in problems[0]
    assert "who answers and the default" in _problems(_task_with(Open="- D-Z: which format"), "task", root)[0]
    assert "not 'D-<code>" in _problems(_task_with(Open="- which format"), "task", root)[0]
    done = _task_with(Open="- D-X: which format — the owner — keep the old one until answered")
    assert task_check.check(_sections(done), "task", task_check.CheckContext(root), TEXTS) == ()


def test_scope_paths_only_in_brief_mode(root: Path) -> None:
    """The Scope-path rule is the brief mode's own flag: the other modes keep their behaviour."""
    sections = {**TASK_SECTIONS, "Scope": "Owns tools/x.py. See /tmp/x and ~/y."}
    assert task_check.check(_sections(sections), "task", task_check.CheckContext(root), TEXTS) == ()
    problems = _problems(sections, "portable", root)
    assert len(problems) == 2
    assert all("another reader cannot open" in problem for problem in problems)
    problems = _problems(sections, "brief", root)
    assert any(problem.startswith("Scope names /tmp/x,") for problem in problems)
    assert any(problem.startswith("Scope names ~/y,") for problem in problems)


def test_order_and_unknown(root: Path) -> None:
    reordered = {
        "Scope": TASK_SECTIONS["Scope"],
        "Goal": TASK_SECTIONS["Goal"],
        "Done when": TASK_SECTIONS["Done when"],
    }
    assert "not in the contract's order" in _problems(reordered, "task", root)[0]
    with_notes = {**TASK_SECTIONS, "Notes": "Anything.", "Appendix": "More."}
    unknown = task_check.check(_sections(with_notes), "task", task_check.CheckContext(root), TEXTS)
    assert unknown == ("Notes", "Appendix")
    with pytest.raises(task_check.ContractError, match="mode wrong"):
        task_check.check(_sections(TASK_SECTIONS), "wrong", task_check.CheckContext(root), TEXTS)
