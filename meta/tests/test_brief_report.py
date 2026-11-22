"""A86.1: ``tools/park/brief.py`` — one test per scenario of the specification's R7."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_AKMON = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location("brief_tool", _AKMON / "tools" / "park" / "brief.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # a dataclass resolves its module by name
    spec.loader.exec_module(module)
    return module


brief = _load()
TEXTS = brief._texts()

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
REPORT_SECTIONS = {
    "Files changed": "- tools/x.py",
    "Public signatures changed": "none",
    "Tests changed": "- meta/tests/test_x.py",
    "Accept-when": "| id | status | test |\n|---|---|---|\n| R1.1 | green | test_a |",
    "Decisions": "none",
    "Out-of-scope findings": "- a defect — route: separate task",
    "Gates": "- pytest → exit 0",
    "Commit": "abc1234",
    "For the orchestrator": "Done.",
}


@pytest.fixture
def root(tmp_path: Path) -> Path:
    (tmp_path / "docs" / "adr").mkdir(parents=True)
    (tmp_path / "docs" / "design").mkdir()
    (tmp_path / "docs" / "adr" / "a.md").write_text("adr\n", encoding="utf-8")
    (tmp_path / "docs" / "design" / "d.md").write_text("design\n", encoding="utf-8")
    return tmp_path


def _document(sections: dict[str, str], title: str = "Brief") -> str:
    return f"# {title}\n\n" + "\n\n".join(f"## {name}\n\n{body}" for name, body in sections.items()) + "\n"


def _refusal(text: str, root: Path) -> str:
    with pytest.raises(brief.BriefError) as caught:
        brief.check_brief(text, root, TEXTS)
    return str(caught.value)


def _with(sections: dict[str, str], name: str, body: str) -> dict[str, str]:
    return {**sections, name: body}


def test_brief_sections(root: Path) -> None:
    brief.check_brief(_document(BRIEF_SECTIONS), root, TEXTS)
    for name in BRIEF_SECTIONS:
        without = {key: value for key, value in BRIEF_SECTIONS.items() if key != name}
        assert f"section {name} is missing" in _refusal(_document(without), root)
    assert "section Goal is missing" in _refusal(_document(_with(BRIEF_SECTIONS, "Goal", "")), root)
    rest = {key: value for key, value in BRIEF_SECTIONS.items() if key not in ("Goal", "Sources")}
    reordered = {"Sources": BRIEF_SECTIONS["Sources"], "Goal": BRIEF_SECTIONS["Goal"], **rest}
    assert "not in the contract's order" in _refusal(_document(reordered), root)
    assert "no checkpoint path" in _refusal(_document(_with(BRIEF_SECTIONS, "Scope", "Owns tools/x.py.")), root)
    assert "no numbered step" in _refusal(_document(_with(BRIEF_SECTIONS, "Do", "Write it.")), root)


def test_report_sections() -> None:
    brief.check_report(_document(REPORT_SECTIONS, "Report"), TEXTS)
    for name in REPORT_SECTIONS:
        without = {key: value for key, value in REPORT_SECTIONS.items() if key != name}
        with pytest.raises(brief.BriefError, match=f"section {name} is missing"):
            brief.check_report(_document(without), TEXTS)
    prose = _with(REPORT_SECTIONS, "Accept-when", "all green")
    with pytest.raises(brief.BriefError, match="no table of criteria"):
        brief.check_report(_document(prose), TEXTS)
    unrouted = _with(REPORT_SECTIONS, "Out-of-scope findings", "- a defect\n- another — route: rejected")
    with pytest.raises(brief.BriefError, match="finding a defect has no route") as caught:
        brief.check_report(_document(unrouted), TEXTS)
    assert len(caught.value.problems) == 1


def test_open_needs_default(root: Path) -> None:
    text = _document(_with(BRIEF_SECTIONS, "Open", "- D-X: which format — the owner"))
    message = _refusal(text, root)
    assert "D-X" in message
    assert "what the stage does until it is answered" in message
    assert "who answers and the default" in _refusal(
        _document(_with(BRIEF_SECTIONS, "Open", "- D-Z: which format")), root
    )
    assert "not 'D-<code>" in _refusal(_document(_with(BRIEF_SECTIONS, "Open", "- which format")), root)
    brief.check_brief(_document(_with(BRIEF_SECTIONS, "Open", "none")), root, TEXTS)


def test_sources_resolve(root: Path) -> None:
    def refused(body: str) -> str:
        return _refusal(_document(_with(BRIEF_SECTIONS, "Sources", body)), root)

    assert "no status" not in refused("- docs/adr/a.md § D14")
    assert "neither a status" in refused("- docs/adr/a.md § D14")
    assert "does not resolve" in refused("- docs/adr/gone.md § D14 — accepted")
    assert "does not resolve" in refused("- `docs/design/gone.md@abc1234`")
    assert "absolute path" in refused("- /etc/hosts — read")
    brief.check_brief(_document(_with(BRIEF_SECTIONS, "Sources", "- https://example.invalid/x — read")), root, TEXTS)
    brief.check_brief(_document(_with(BRIEF_SECTIONS, "Sources", "none")), root, TEXTS)


def test_done_when_expected(root: Path) -> None:
    def refused(body: str) -> str:
        return _refusal(_document(_with(BRIEF_SECTIONS, "Done when", body)), root)

    assert "gate `uv run pytest` in Done when has no expected result" in refused("- R1.1\n- `uv run pytest`")
    assert "no expected result" in refused("- `uv run pytest` →")
    brief.check_brief(_document(_with(BRIEF_SECTIONS, "Done when", "- `uv run pytest -q → exit 0`")), root, TEXTS)
    brief.check_brief(_document(_with(BRIEF_SECTIONS, "Done when", "- `uv run pytest -q` → exit 0")), root, TEXTS)


def test_command_line(root: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = tmp_path / "brief.md"
    good.write_text(_document(BRIEF_SECTIONS), encoding="utf-8")
    assert brief.main(["check-brief", str(good), "--root", str(root)]) == 0
    assert "follows its contract" in capsys.readouterr().out
    bad = tmp_path / "report.md"
    bad.write_text("# Report\n", encoding="utf-8")
    assert brief.main(["check-report", str(bad), "--root", str(root)]) == 1
    assert capsys.readouterr().err.count("error: ") == len(TEXTS["report_sections"])
    assert brief.main(["check-brief", str(tmp_path / "none.md"), "--root", str(root)]) == 1
