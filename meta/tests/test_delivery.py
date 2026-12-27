"""Unit tests for the channels (``tools/model_routing/delivery.py``), specification R9 and R11. No real session."""

from __future__ import annotations

import sys
from pathlib import Path

_AKMON = Path(__file__).resolve().parents[2]
for _folder in (_AKMON / "tools" / "model_routing", Path(__file__).resolve().parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import delivery  # noqa: E402
from routekit import FakeHc, terminal  # noqa: E402

DATA = delivery.read_data()
LINE = "Read the brief at /p/BRIEF.md."


def _adapters(hc: FakeHc, path: str | None = None) -> dict:
    wrapper = delivery.Wrapper({"PATH": path if path is not None else f"{hc.folder}:/usr/bin:/bin"}, DATA)
    return delivery.default_adapters(wrapper, DATA)


def _deliver(endpoint: delivery.Endpoint, adapters: dict) -> tuple[delivery.Attempt, ...]:
    offered = delivery.ladder(endpoint, DATA)
    return delivery.deliver(endpoint, LINE, offered.channels, adapters, DATA)


def test_an_unavailable_channel_is_skipped(tmp_path: Path):
    hc = FakeHc(tmp_path / "bin")
    endpoint = delivery.Endpoint("claude", terminal="t1", inbox=str(tmp_path / "inbox"))
    attempts = _deliver(endpoint, _adapters(hc, path=str(tmp_path / "nowhere")))
    assert [(item.channel, item.result) for item in attempts] == [("wrapper", "unavailable"), ("inbox", "sent")]
    assert "not on PATH" in attempts[0].reason
    assert [path.read_text() for path in (tmp_path / "inbox").iterdir()] == [LINE + "\n"]
    assert hc.calls() == []


def test_the_manual_send_is_the_floor(tmp_path: Path):
    hc = FakeHc(tmp_path / "bin")
    endpoint = delivery.Endpoint("opencode")
    assert delivery.ladder(endpoint, DATA).channels == ("manual",)
    attempts = _deliver(endpoint, _adapters(hc))
    assert [(item.channel, item.result) for item in attempts] == [("manual", "handed")]
    assert delivery.remaining(("manual",), {"manual": 0.0}, 10**9, DATA) == ("manual",)


def test_a_busy_peer_is_deferred(tmp_path: Path):
    hc = FakeHc(tmp_path / "bin")
    endpoint = delivery.Endpoint("claude", terminal="t1", inbox=str(tmp_path / "inbox"))
    for state in ("working", "blocked"):
        hc.set({"t1": terminal(app="claude-code", state=state)})
        attempts = _deliver(endpoint, _adapters(hc))
        assert [(item.channel, item.result) for item in attempts] == [("wrapper", "deferred")]
    assert hc.calls("send") == []
    # A turn that started after the look: the wrapper's own condition refuses the send.
    hc.set({"t1": terminal(app="claude-code", state="idle")}, send=10)
    attempts = _deliver(endpoint, _adapters(hc))
    assert [(item.channel, item.result) for item in attempts] == [("wrapper", "deferred")]
    assert hc.calls("send") == [["send", "t1", LINE, "--json", "--if", "idle"]]
    assert not (tmp_path / "inbox").exists()
    used = {option for call in hc.calls() for option in call if option.startswith("--")}
    assert "--force" not in used
    assert not {call[0] for call in hc.calls()} & {"keys", "interrupt"}


def test_a_finished_turn_takes_the_next_line(tmp_path: Path):
    hc = FakeHc(tmp_path / "bin")
    hc.set({"t1": terminal(app="claude-code", state="done")})
    attempts = _deliver(delivery.Endpoint("claude", terminal="t1"), _adapters(hc))
    assert [(item.channel, item.result) for item in attempts] == [("wrapper", "sent")]
    assert hc.calls("send") == [["send", "t1", LINE, "--json"]]


def test_a_terminal_without_a_session_is_never_typed_into(tmp_path: Path):
    hc = FakeHc(tmp_path / "bin")
    hc.set({"t1": terminal(program="bash")})
    attempts = _deliver(delivery.Endpoint("claude", terminal="t1"), _adapters(hc))
    assert [(item.channel, item.result) for item in attempts] == [("wrapper", "unavailable"), ("manual", "handed")]
    assert hc.calls("send") == []


def test_a_missing_terminal_is_unavailable(tmp_path: Path):
    hc = FakeHc(tmp_path / "bin")
    attempts = _deliver(delivery.Endpoint("claude", terminal="t7"), _adapters(hc))
    assert [(item.channel, item.result) for item in attempts] == [("wrapper", "unavailable"), ("manual", "handed")]


def test_an_error_without_a_message_falls_back_to_the_exit_status(tmp_path: Path):
    hc = FakeHc(tmp_path / "bin")
    (hc.folder / "hc").write_text("#!/bin/sh\necho '{\"error\": {}}'\nexit 7\n", encoding="utf-8")
    attempts = _deliver(delivery.Endpoint("claude", terminal="t1"), _adapters(hc))
    assert attempts[0].reason == "hc: exit 7"


def test_a_native_channel_is_only_offered_between_claude_sessions():
    peer = delivery.Endpoint("claude", sender="claude", native="peer-session")
    assert delivery.ladder(peer, DATA).channels == ("native", "manual")
    other = delivery.ladder(delivery.Endpoint("claude", sender="codex", native="peer-session"), DATA)
    assert other.channels == ("manual",)
    assert "native" in other.gaps[0]


def test_every_measured_row_names_a_measurement():
    text = (_AKMON / "meta" / "MEASUREMENTS.md").read_text(encoding="utf-8")
    for rung in DATA["rungs"]:
        if rung["needs_measurement"]:
            assert rung["measured"]
            for row in rung["measured"].values():
                assert f"- {row} ·" in text


def test_the_turn_count_is_read_from_the_terminal(tmp_path: Path):
    hc = FakeHc(tmp_path / "bin")
    wrapper = delivery.Wrapper({"PATH": f"{hc.folder}:/usr/bin:/bin"}, DATA)
    hc.set({"t1": {**terminal(app="claude-code", state="idle"), "turn": 7}})
    assert wrapper.turns("t1") == 7
    hc.set({"t1": {**terminal(app="claude-code", state="idle"), "turn": 7.0}})
    assert wrapper.turns("t1") == 7
    hc.set({"t1": {**terminal(app="claude-code", state="idle"), "turn": 7.5}})
    assert wrapper.turns("t1") is None
    hc.set({"t1": terminal(app="claude-code", state="idle")})
    assert wrapper.turns("t1") is None
    hc.set({"t1": {**terminal(app="claude-code", state="idle"), "turn": "7"}})
    assert wrapper.turns("t1") is None
    assert wrapper.turns("t7") is None


def test_identity_differs_only_on_fields_both_know():
    stored = delivery.Identity(address="t1", pid=10, program="codex", program_pid=5)
    assert not stored.differs(delivery.Identity(address="t1", pid=10, app="codex", program="codex", program_pid=5))
    assert stored.differs(delivery.Identity(address="t1", pid=10, program="codex", program_pid=6))


def test_start_argv_is_data():
    assert delivery.start_argv("codex", "gpt-x", DATA) == ["codex", "--model", "gpt-x"]
    assert delivery.start_argv("claude", None, DATA) == ["claude"]
    assert delivery.start_argv("pi", None, DATA) is None
    for row in DATA["start"]["harnesses"].values():
        assert not [item for item in row["argv"] + row["model"] if "dangerous" in item or "yolo" in item]
