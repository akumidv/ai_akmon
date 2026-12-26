"""Unit tests for the control of live sessions (``tools/model_routing/route.py``): specification R7, R9, R11 to R15.

The wrapper is a fake ``hc`` script on PATH and the clock is the test's: no test starts a session.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

_AKMON = Path(__file__).resolve().parents[2]
for _folder in (_AKMON / "tools" / "model_routing", Path(__file__).resolve().parent):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import delivery  # noqa: E402
import launch  # noqa: E402
import route  # noqa: E402
import routing  # noqa: E402
from routekit import REPORT_BODY, Project, terminal  # noqa: E402

park = launch.park


@pytest.fixture(autouse=True)
def _isolated_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for variable in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))


@pytest.fixture
def project(tmp_path: Path) -> Project:
    return Project(tmp_path)


def _run(project: Project, *argv: str, root: Path | None = None, **kwargs: object) -> int:
    ports = route.Ports(project.env, project.root, project.clock, project.sleep, **kwargs)
    return route.main(["--project-root", str(root or project.root), *argv], ports)


def _json(project: Project, capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, dict]:
    capsys.readouterr()
    code = _run(project, *argv, "--json")
    return code, json.loads(capsys.readouterr().out)


def _enroll(project: Project, name: str = "bob", harness: str = "claude", *extra: str) -> None:
    extra = extra or ("--terminal", "t1")
    assert _run(project, "enroll", name, "--harness", harness, *extra) == 0


def _send(project: Project, *extra: str, peer: str = "bob", brief: Path | None = None) -> int:
    return _run(project, "send", str(brief or project.brief), "--to", peer, *extra)


def _state_dir(project: Project) -> Path:
    return project.root / "_aitna" / ".local" / "route"


def _records(project: Project) -> list[dict]:
    return [json.loads(path.read_text()) for path in sorted((_state_dir(project) / "assignments").glob("*.json"))]


def _record(project: Project) -> dict:
    (record,) = _records(project)
    return record


def _status(project: Project, capsys: pytest.CaptureFixture[str]) -> dict:
    return _json(project, capsys, "status", _record(project)["id"])[1]


def _report(project: Project, *, ack: str | None = None, body: str = REPORT_BODY, ready: bool = True) -> Path:
    record = _record(project)
    path = Path(record["report"])
    first = ack or f"ACK {record['id']} {record['incarnation']}"
    closing = f"=== REPORT READY {record['id']} ===\n" if ready else ""
    path.write_text(f"{first}\n{body}\n{closing}", encoding="utf-8")
    return path


# R7: the style permits the target


def _headless(tmp_path: Path, style: str, launcher):
    root = tmp_path / "project"
    (root / "_aitna" / ".ergon" / "C5-alpha" / "1").mkdir(parents=True)
    Project.add_marker(root)
    for args in (("init", "-q"), ("add", "AGENTS.md"), ("commit", "-q", "-m", "init")):
        _git(root, *args)
    worktree = root / ".worktrees" / "C5-alpha.1"
    _git(root, "worktree", "add", "-q", str(worktree), "-b", "_aitna/C5-alpha.1")
    Project.add_marker(worktree)
    registry = routing.load_registry(_AKMON, root)
    registry["providers"]["fake"] = {"argv": ["fake-carrier"]}
    request = launch.CallRequest("call-0123456789", "implement", routing.launch_target(registry, "fake", root), "do it")
    site = launch.Site(
        root=worktree,
        report_dir=worktree / "reports",
        evaluations=launch.evaluations_path(root),
        env={},
        lease=launch.lease_context(time.time()),
    )
    holder = park.Holder("claude", "s1", park._machine_label(), str(worktree))
    brief = worktree / "BRIEF.md"
    work = route.HeadlessWork(request, brief, site, style, holder)
    outcome = route.route_headless(work, registry, {}, launcher=launcher)
    return root, outcome


def _git(cwd: Path, *args: str) -> None:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run(["git", *identity, *args], cwd=cwd, check=True, capture_output=True)


def test_controlling_recommends_headless(tmp_path: Path):
    def never(*_args):
        raise AssertionError("launched")

    root, outcome = _headless(tmp_path, "controlling", never)
    text = "\n".join(outcome.lines)
    assert "nothing is launched" in text
    assert "BRIEF.md" in text
    assert "command: fake-carrier" in text
    record = json.loads(outcome.record.read_text())
    assert record["state"] == "draft"
    assert outcome.record.is_relative_to(root / "_aitna" / ".local" / "route")
    assert outcome.result is None


def test_delegating_launches_under_lease(tmp_path: Path):
    folder = tmp_path / "project" / "_aitna" / ".ergon" / "C5-alpha" / "1"
    held: list[str] = []

    def launcher(request, _registry, _stored, site):
        held.append(park.read_lease(folder, park._texts()).holder.session_id)
        return launch.CallResult(request.call_id, 0, site.report_dir / "r.md", None, None)

    _root, outcome = _headless(tmp_path, "delegating", launcher)
    assert held == ["s1"]
    assert park.read_lease(folder, park._texts()) is None
    assert outcome.lines[0].endswith("r.md")
    assert outcome.record is None


def test_autonomous_no_live_session(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    project.env["AKMON_ACTOR"] = "autonomous"
    assert _send(project) == 1
    assert "autonomous" in capsys.readouterr().err
    assert project.hc.calls("send") == []
    assert _records(project) == []
    assert _run(project, "open", "new", "--harness", "claude", "--worktree", str(project.root)) == 1
    assert project.hc.calls("run") == []


# R9, R11: the ladder


def test_unmeasured_messaging_falls_back(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project, "bob", "opencode", "--terminal", "t1", "--inbox")
    capsys.readouterr()
    assert _send(project) == 0
    out = capsys.readouterr().out
    assert "via inbox: sent" in out
    assert "wrapper: not measured for harness opencode" in out
    assert project.hc.calls("send") == []


def test_no_ack_moves_one_rung_down(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project, "bob", "claude", "--terminal", "t1", "--inbox")
    assert _send(project) == 0
    first = _record(project)
    assert _send(project) == 1
    assert "no acknowledgement is due until" in capsys.readouterr().err
    project.now += 301
    code, sent = _json(project, capsys, "send", str(project.brief), "--to", "bob")
    assert (code, sent["channel"], sent["result"]) == (0, "inbox", "sent")
    assert (sent["id"], sent["incarnation"]) == (first["id"], first["incarnation"])
    assert len(project.hc.calls("send")) == 1
    project.now += 601
    code, sent = _json(project, capsys, "send", str(project.brief), "--to", "bob")
    assert (code, sent["channel"], sent["result"]) == (3, "manual", "handed")


def test_a_deferred_peer_stays_on_its_rung_for_the_bound(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    project.hc.set({"t1": terminal(app="claude-code", state="idle")}, send=10)
    assert _send(project) == 4
    project.now += 100
    assert _send(project) == 4
    project.now += 201
    assert _send(project) == 3


def test_a_native_message_is_handed_to_the_agent(project: Project, capsys: pytest.CaptureFixture[str]):
    project.env["CLAUDECODE"] = "1"
    _enroll(project, "bob", "claude", "--native", "bob-session")
    capsys.readouterr()
    assert _send(project) == 3
    out = capsys.readouterr().out
    record = _record(project)
    line = f"Read the brief at {project.brief}."
    assert '"bob-session"' in out
    assert line in out
    assert f"ACK {record['id']} 1" in out
    assert [item["result"] for item in record["attempts"]] == ["handed"]
    assert _status(project, capsys)["state"] == "ready"
    assert _run(project, "sent", record["id"], "--channel", "manual") == 1
    assert _run(project, "sent", record["id"], "--channel", "native") == 0
    assert _status(project, capsys)["state"] == "sent"


# R12: the files decide


def test_no_ack_is_unknown(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    assert _send(project) == 0
    assert _status(project, capsys)["state"] == "sent"
    project.now += 301
    assert _status(project, capsys)["state"] == "unknown"


def test_another_id_closes_nothing(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    assert _send(project) == 0
    identifier = _record(project)["id"]
    for first in ("ACK call-ffffffffff 1", f"ACK {identifier} 7"):
        _report(project, ack=first)
        view = _status(project, capsys)
        assert view["state"] == "sent"
        assert first in view["notes"][0]
        assert _run(project, "accept", identifier) == 1
    path = _report(project, ready=False)
    path.write_text(path.read_text() + "=== REPORT READY call-ffffffffff ===\n", encoding="utf-8")
    view = _status(project, capsys)
    assert view["state"] == "working"
    assert "call-ffffffffff" in view["notes"][0]


def test_a_finished_turn_is_not_a_report(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    assert _send(project) == 0
    project.hc.set({"t1": terminal(app="claude-code", state="done")})
    _report(project, ready=False)
    assert _status(project, capsys)["state"] == "working"
    code = _run(project, "wait", _record(project)["id"], "--timeout", "5")
    assert code == 1


def test_a_cut_report_is_working(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    assert _send(project) == 0
    record = _record(project)
    path = _report(project, ready=False, body="## Files changed\n\n=== REPORT READY")
    assert _status(project, capsys)["state"] == "working"
    text = f"﻿ACK {record['id']} 1\r\n{REPORT_BODY}\r\n=== REPORT READY {record['id']} ===\r\n\r\n"
    path.write_bytes(text.encode("utf-8"))
    assert _status(project, capsys)["state"] == "reported"


def test_wait_returns_on_a_change_and_bounds(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    assert _send(project) == 0
    identifier = _record(project)["id"]
    start = project.now
    assert _run(project, "wait", identifier, "--timeout", "7") == 1
    assert project.now - start == 7

    def arrives(seconds: float) -> None:
        project.now += seconds
        _report(project)

    project.sleep = arrives
    assert _run(project, "wait", identifier) == 0
    assert _run(project, "wait", identifier, "--timeout", "111") == 2


def test_wait_after_a_deferred_send_returns_at_once(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    project.hc.set({"t1": terminal(app="claude-code", state="working")})
    assert _send(project) == 4
    start = project.now
    assert _run(project, "wait", _record(project)["id"], "--timeout", "60") == 1
    assert project.now == start


# R13: one writer


def test_a_started_assignment_is_not_sent_again(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    assert _send(project) == 0
    _report(project, ready=False)
    project.now += 10_000
    capsys.readouterr()
    assert _send(project) == 1
    assert "working" in capsys.readouterr().err
    assert len(project.hc.calls("send")) == 1


def test_another_peer_needs_a_release(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    _enroll(project, "eve", "claude", "--inbox")
    assert _send(project) == 0
    project.now += 301
    identifier = _record(project)["id"]
    assert _status(project, capsys)["state"] == "unknown"
    capsys.readouterr()
    assert _send(project, peer="eve") == 1
    assert f"route release {identifier}" in capsys.readouterr().err
    assert _run(project, "release", identifier) == 0
    assert _send(project, peer="eve") == 0
    record = _record(project)
    assert (record["id"], record["peer"], record["incarnation"]) == (identifier, "eve", 2)


def test_work_that_writes_holds_its_lease(project: Project, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    root = tmp_path / "writes"
    (root / "_aitna" / ".ergon" / "C5-alpha" / "1").mkdir(parents=True)
    Project.add_marker(root)
    for args in (("init", "-q"), ("add", "AGENTS.md"), ("commit", "-q", "-m", "init")):
        _git(root, *args)
    worktree = root / ".worktrees" / "C5-alpha.1"
    _git(root, "worktree", "add", "-q", str(worktree), "-b", "_aitna/C5-alpha.1")
    Project.add_marker(worktree)
    brief = Project.add_brief(worktree, "job")
    project.now = time.time()
    assert _run(project, "enroll", "bob", "--harness", "claude", "--inbox", root=worktree) == 0
    send = ("send", str(brief), "--to", "bob", "--writes", "--worktree", str(worktree))
    capsys.readouterr()
    assert _run(project, *send, root=worktree) == 1
    assert "no live lease" in capsys.readouterr().err
    assert not (root / "_aitna" / ".local" / "route" / "assignments").exists()
    assert _run(project, "send", str(brief), "--to", "bob", "--writes", root=worktree) == 1
    holder = park.Holder("", "", park._machine_label(), str(worktree))
    folder = root / "_aitna" / ".ergon" / "C5-alpha" / "1"
    park.acquire_lease(folder, holder, park._texts(), launch.lease_context(time.time()))
    assert _run(project, *send, root=worktree) == 0
    # The records of a linked worktree are the main checkout's.
    assert list((root / "_aitna" / ".local" / "route" / "assignments").glob("*.json"))


def test_two_sends_at_once_make_one_assignment(project: Project):
    _enroll(project, "bob", "claude", "--inbox")
    entered, release = threading.Event(), threading.Event()

    def slow(_endpoint, _line, _bound):
        entered.set()
        release.wait(10)
        return delivery.Attempt("inbox", delivery.Result.SENT, "ok")

    codes: list[int] = []
    first = threading.Thread(target=lambda: codes.append(_run(project, *_args(project), adapters={"inbox": slow})))
    first.start()
    assert entered.wait(10)
    assert _run(project, *_args(project)) == 1
    release.set()
    first.join(10)
    assert codes == [0]
    assert len(_records(project)) == 1


def _args(project: Project) -> tuple[str, ...]:
    return ("send", str(project.brief), "--to", "bob")


def test_two_briefs_cannot_share_a_report(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    assert _send(project) == 0
    second = project.brief.with_name("OTHER.md")
    second.write_text(project.brief.read_text(), encoding="utf-8")
    capsys.readouterr()
    assert _send(project, brief=second) == 1
    assert "belongs to open assignment" in capsys.readouterr().err
    assert _send(project, "--report", "elsewhere.md", brief=second) == 0


# R14: enrolled peers


def test_a_stranger_is_refused(project: Project, capsys: pytest.CaptureFixture[str]):
    assert _send(project, peer="mallory") == 1
    err = capsys.readouterr().err
    assert "route enroll mallory --harness" in err
    assert project.hc.calls() == []
    assert _records(project) == []


@pytest.mark.parametrize(
    "changed",
    [
        {"program": "bash"},
        {"cwd": "/elsewhere"},
        {"pid": 101},
    ],
)
def test_a_changed_session_is_refused(project: Project, capsys: pytest.CaptureFixture[str], changed: dict):
    _enroll(project)
    project.hc.set({"t1": terminal(app="claude-code", state="idle", **changed)})
    capsys.readouterr()
    assert _send(project) == 1
    assert "another session or folder" in capsys.readouterr().err
    assert project.hc.calls("send") == []
    assert _records(project) == []


def test_controlling_asks_before_a_live_send(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    project.set_style("controlling")
    capsys.readouterr()
    assert _send(project) == 1
    err = capsys.readouterr().err
    assert "bob" in err
    assert str(project.brief) in err
    assert "wrapper" in err
    assert project.hc.calls("send") == []
    assert _records(project) == []
    assert _send(project, "--confirmed") == 0
    assert len(project.hc.calls("send")) == 1


def test_a_worktree_session_obeys_the_main_checkouts_style(tmp_path: Path):
    main, worktree = tmp_path / "main", tmp_path / "wt"
    Project.add_marker(main)
    Project.add_marker(worktree)
    (main / "_aitna" / ".local").mkdir()
    (main / "_aitna" / ".local" / "work.json").write_text('{"style": "controlling"}', encoding="utf-8")
    assert route._style(worktree, main, None) == "controlling"


def test_an_opened_session_is_left_at_its_dialog(project: Project, capsys: pytest.CaptureFixture[str]):
    project.hc.set({"t9": terminal("t9", program="codex")})
    argv = ("open", "new", "--harness", "codex", "--worktree", str(project.root))
    assert _run(project, *argv) == 0
    out = capsys.readouterr().out
    assert "terminal t9" in out
    assert "answers what it asks" in out
    (run,) = project.hc.calls("run")
    assert run[-3:] == ["--cwd", str(project.root), "codex"]
    assert not [item for item in run if item.startswith("--dangerously") or item == "--yolo"]
    assert {call[0] for call in project.hc.calls()} <= {"run", "get"}
    peers = json.loads((_state_dir(project) / "peers.json").read_text())["peers"]
    assert peers["new"]["terminal"] == "t9"
    assert peers["new"]["identity"]["program"] == "codex"


def test_an_idle_opened_session_is_reported_idle(project: Project, capsys: pytest.CaptureFixture[str]):
    project.hc.set({"t9": terminal("t9", app="claude-code", state="idle")})
    assert _run(project, "open", "new", "--harness", "claude", "--worktree", str(project.root), "--model", "x-1") == 0
    assert "it is idle" in capsys.readouterr().out
    assert project.hc.calls("run")[0][-3:] == ["claude", "--model", "x-1"]


# R15: a result is accepted by the head, in bounded rounds


def test_acceptance_closes_and_writes_one_row(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    assert _send(project) == 0
    identifier = _record(project)["id"]
    rows = launch.evaluations_path(project.root)
    _report(project, body="## Files changed\n\n- x\n")
    capsys.readouterr()
    assert _run(project, "accept", identifier) == 1
    assert "section Gates is missing" in capsys.readouterr().err
    assert not rows.exists()
    _report(project)
    project.now += 5
    assert _run(project, "accept", identifier) == 0
    assert "nothing is committed" in capsys.readouterr().out
    (row,) = launch.read_evaluations(rows)
    assert (row.call_id, row.target_kind, row.carrier, row.model) == (identifier, "live-session", "claude", "unknown")
    assert row.wall_ms == 5000
    assert _status(project, capsys)["state"] == "accepted"
    assert _run(project, "accept", identifier) == 1
    assert len(launch.read_evaluations(rows)) == 1


def test_remarks_open_two_rounds_at_most(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    assert _send(project) == 0
    identifier = _record(project)["id"]
    remarks = project.root / "remarks.txt"
    remarks.write_text("do it again\n", encoding="utf-8")
    command = ("return", identifier, "--remarks", str(remarks))
    assert _run(project, *command) == 1
    for round_number in (1, 2):
        _report(project)
        assert _run(project, *command) == 0
        written = project.brief.with_name(f"BRIEF-remarks-{identifier}-{round_number}.md")
        assert written.read_text() == "do it again\n"
        line = project.hc.calls("send")[-1][2]
        assert f"ACK {identifier} {round_number + 1}" in line
        assert str(written) in line
        assert _status(project, capsys)["state"] == "sent"
    _report(project)
    capsys.readouterr()
    assert _run(project, *command) == 1
    assert "no third return" in capsys.readouterr().err
    assert len(project.hc.calls("send")) == 3


def test_a_remarks_file_already_there_is_not_replaced(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    assert _send(project) == 0
    identifier = _record(project)["id"]
    _report(project)
    taken = project.brief.with_name(f"BRIEF-remarks-{identifier}-1.md")
    taken.write_text("earlier\n", encoding="utf-8")
    remarks = project.root / "remarks.txt"
    remarks.write_text("again\n", encoding="utf-8")
    capsys.readouterr()
    assert _run(project, "return", identifier, "--remarks", str(remarks)) == 1
    expected = f"route: the remarks file {taken} is already there; move it away and return again\n"
    assert capsys.readouterr().err == expected
    assert taken.read_text(encoding="utf-8") == "earlier\n"


def test_a_controlling_return_is_recorded_and_not_sent(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    assert _send(project) == 0
    _report(project)
    project.set_style("controlling")
    remarks = project.root / "remarks.txt"
    remarks.write_text("again\n", encoding="utf-8")
    assert _run(project, "return", _record(project)["id"], "--remarks", str(remarks)) == 1
    assert len(project.hc.calls("send")) == 1
    assert _status(project, capsys)["state"] == "returned"
    assert _send(project, "--confirmed") == 0


# enrolment and bad input


def test_enrolment_is_listed_and_changed_only_with_replace(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project, "bob", "claude", "--terminal", "t1", "--inbox", "--native", "n")
    capsys.readouterr()
    assert _run(project, "peers") == 0
    assert "channels=native,wrapper,inbox,manual" in capsys.readouterr().out
    assert _run(project, "enroll", "bob", "--harness", "codex") == 1
    assert _run(project, "enroll", "bob", "--harness", "codex", "--replace") == 0
    assert _run(project, "enroll", "eve", "--harness", "claude", "--terminal", "t404") == 1
    capsys.readouterr()
    assert _run(project, "peers") == 0
    assert "eve" not in capsys.readouterr().out


@pytest.mark.parametrize(
    ("argv", "code"),
    [
        (("enroll", "../x", "--harness", "claude"), 2),
        (("enroll", "a b", "--harness", "claude"), 2),
        (("enroll", "bob", "--harness", "claude", "--terminal=--force"), 2),
        (("open", "bob", "--harness", "claude", "--worktree", ".", "--model=--yolo"), 2),
        (("accept", "../../etc"), 2),
        (("status", "call-zzz"), 2),
        (("status", "call-0000000000"), 1),
    ],
)
def test_bad_input_is_refused(project: Project, argv: tuple[str, ...], code: int):
    assert _run(project, *argv) == code
    assert project.hc.calls() == []


def test_a_brief_that_breaks_its_contract_is_not_sent(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    project.brief.write_text("# Brief\n", encoding="utf-8")
    capsys.readouterr()
    assert _send(project) == 1
    assert "section Goal is missing" in capsys.readouterr().err
    assert project.hc.calls("send") == []
