"""Unit tests for the control of live sessions (``tools/model_routing/route.py``): specification R7, R9, R11 to R15.

The wrapper is a fake ``hc`` script on PATH and the clock is the test's: no test starts a session.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import shutil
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
from routekit import BRIEF, REPORT_BODY, Project, terminal  # noqa: E402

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


_DEFAULT_REPORT_BODY = REPORT_BODY + "\nFrom the developer: none\n"


def _report(
    project: Project,
    *,
    ack: str | None = None,
    body: str = _DEFAULT_REPORT_BODY,
    ready: bool = True,
    record: dict | None = None,
) -> Path:
    record = record if record is not None else _record(project)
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
    sender = ("--session-provider", "claude", "--session-id", "s1")
    send = ("send", str(brief), "--to", "bob", "--writes", "--worktree", str(worktree))
    capsys.readouterr()
    assert _run(project, *sender, *send, root=worktree) == 1
    assert "park hold C5 --number 1" in capsys.readouterr().err
    assert not (root / "_aitna" / ".local" / "route" / "assignments").exists()
    assert _run(project, *sender, "send", str(brief), "--to", "bob", "--writes", root=worktree) == 1
    holder = park.Holder("claude", "s1", park._machine_label(), str(worktree))
    folder = root / "_aitna" / ".ergon" / "C5-alpha" / "1"
    park.acquire_lease(folder, holder, park._texts(), launch.lease_context(time.time()))
    assert _run(project, *sender, *send, root=worktree) == 0
    # The records of a linked worktree are the main checkout's.
    assert list((root / "_aitna" / ".local" / "route" / "assignments").glob("*.json"))


# R2 (places of work): the tree a send that writes is judged against


def _write_repo(tmp_path: Path) -> tuple[Path, Path, Path]:
    """A git project with the ergon ``A1-alpha``, athlos 1 and its job worktree: ``(root, worktree, folder)``."""
    root = tmp_path / "repo"
    folder = root / "_aitna" / ".ergon" / "A1-alpha" / "1"
    folder.mkdir(parents=True)
    Project.add_marker(root)
    for args in (("init", "-q"), ("add", "AGENTS.md"), ("commit", "-q", "-m", "init")):
        _git(root, *args)
    worktree = root / ".worktrees" / "A1-alpha.1"
    _git(root, "worktree", "add", "-q", str(worktree), "-b", "_aitna/A1-alpha.1")
    Project.add_marker(worktree)
    return root, worktree, folder


def _enroll_in(project: Project, root: Path) -> None:
    assert _run(project, "enroll", "bob", "--harness", "claude", "--inbox", root=root) == 0


def _hold_athlos(root: Path, session: str, worktree: Path, number: int = 1) -> Path:
    """Take the lease of A1-alpha.<number> for ``session`` in ``worktree``; its folder, for the tests to hold."""
    folder = root / "_aitna" / ".ergon" / "A1-alpha" / str(number)
    holder = park.Holder("claude", session, park._machine_label(), str(worktree))
    park.acquire_lease(folder, holder, park._texts(), launch.lease_context(time.time()))
    return folder


def _assignments(root: Path) -> list[Path]:
    return list((root / "_aitna" / ".local" / "route" / "assignments").glob("*.json"))


def _sourceless_brief(root: Path) -> Path:
    """A brief whose Sources name nothing: the brief check passes for any worktree."""
    path = root / "job" / "BRIEF.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(BRIEF.replace("- `docs/d.md@abc1234` — design", "none"), encoding="utf-8")
    return path


def test_a_writer_in_the_current_tree(project: Project, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    """R2.1: the sender holds the main checkout, and the brief that writes is sent for it."""
    root, _worktree, _folder = _write_repo(tmp_path)
    _enroll_in(project, root)
    project.now = time.time()
    _hold_athlos(root, "s1", root)
    brief = _sourceless_brief(root)
    capsys.readouterr()
    assert (
        _run(
            project,
            "--session-provider",
            "claude",
            "--session-id",
            "s1",
            "send",
            str(brief),
            "--to",
            "bob",
            "--writes",
            root=root,
        )
        == 0
    )
    assert len(_assignments(root)) == 1


def test_a_tree_the_sender_does_not_hold(project: Project, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    """R2.2: a tree held by nobody is refused, naming the lease to take."""
    root, _worktree, _folder = _write_repo(tmp_path)
    _enroll_in(project, root)
    brief = _sourceless_brief(root)
    capsys.readouterr()
    assert (
        _run(
            project,
            "--session-provider",
            "claude",
            "--session-id",
            "a",
            "send",
            str(brief),
            "--to",
            "bob",
            "--writes",
            root=root,
        )
        == 1
    )
    assert "park hold --tree" in capsys.readouterr().err
    assert _assignments(root) == []


def test_a_write_to_a_place_that_is_no_tree_is_refused(
    project: Project, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    root, worktree, _folder = _write_repo(tmp_path)
    _enroll_in(project, root)
    brief = _sourceless_brief(root)
    sender = ("--session-provider", "claude", "--session-id", "a")
    for place in (root / "nope", root / "AGENTS.md"):
        capsys.readouterr()
        assert (
            _run(project, *sender, "send", str(brief), "--to", "bob", "--writes", "--worktree", str(place), root=root)
            == 1
        )
        assert "not a folder" in capsys.readouterr().err
    other = tmp_path / "other"
    other.mkdir()
    _git(other, "init", "-q")
    nested = root / "nested"
    nested.mkdir()
    _git(nested, "init", "-q")
    for place in (other, nested):
        capsys.readouterr()
        assert (
            _run(project, *sender, "send", str(brief), "--to", "bob", "--writes", "--worktree", str(place), root=root)
            == 1
        )
        assert "not a tree of the project" in capsys.readouterr().err
    shutil.rmtree(worktree)
    capsys.readouterr()
    assert (
        _run(project, *sender, "send", str(brief), "--to", "bob", "--writes", "--worktree", str(worktree), root=root)
        == 1
    )
    assert "not a folder" in capsys.readouterr().err
    assert _assignments(root) == []


def test_a_write_needs_a_named_sender(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    for flags in ((), ("--session-provider", "claude"), ("--session-id", "s1")):
        capsys.readouterr()
        assert _run(project, *flags, "send", str(project.brief), "--to", "bob", "--writes") == 1
        err = capsys.readouterr().err
        assert "--session-provider" in err and "--session-id" in err
    assert _records(project) == []


def test_a_write_to_a_tree_another_session_holds_is_refused(
    project: Project, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    root, _worktree, _folder = _write_repo(tmp_path)
    _enroll_in(project, root)
    _hold_athlos(root, "z", root)
    brief = _sourceless_brief(root)
    capsys.readouterr()
    assert (
        _run(
            project,
            "--session-provider",
            "claude",
            "--session-id",
            "a",
            "send",
            str(brief),
            "--to",
            "bob",
            "--writes",
            root=root,
        )
        == 1
    )
    err = capsys.readouterr().err
    assert "held by" in err and "A1-alpha/1" in err and "claude z" in err
    # The sender's own lease of the tree does not pass another's.
    _hold_athlos(root, "a", root, number=2)
    capsys.readouterr()
    assert (
        _run(
            project,
            "--session-provider",
            "claude",
            "--session-id",
            "a",
            "send",
            str(brief),
            "--to",
            "bob",
            "--writes",
            root=root,
        )
        == 1
    )
    assert _assignments(root) == []


def test_a_write_to_an_unheld_tree_names_the_command(
    project: Project, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    root, worktree, _folder = _write_repo(tmp_path)
    _enroll_in(project, root)
    brief = _sourceless_brief(root)
    sender = ("--session-provider", "claude", "--session-id", "a")
    capsys.readouterr()
    assert (
        _run(project, *sender, "send", str(brief), "--to", "bob", "--writes", "--worktree", str(worktree), root=root)
        == 1
    )
    err = capsys.readouterr().err
    assert "park hold A1 --number 1" in err and "run in it" in err
    odd = root / ".worktrees" / "odd"
    _git(root, "worktree", "add", "-q", str(odd), "-b", "odd")
    capsys.readouterr()
    assert _run(project, *sender, "send", str(brief), "--to", "bob", "--writes", "--worktree", str(odd), root=root) == 1
    assert "<ergon> --number <n>" in capsys.readouterr().err
    capsys.readouterr()
    assert _run(project, *sender, "send", str(brief), "--to", "bob", "--writes", root=root) == 1
    assert "park hold --tree" in capsys.readouterr().err


def test_a_project_in_a_subfolder_names_the_tree_lease(
    project: Project, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    """The main checkout is git's top level, not the project folder inside it."""
    root, _worktree, _folder = _write_repo(tmp_path)
    inner = root / "pkg"
    inner.mkdir()
    Project.add_marker(inner)
    _enroll_in(project, inner)
    brief = _sourceless_brief(inner)
    sender = ("--session-provider", "claude", "--session-id", "a")
    capsys.readouterr()
    assert _run(project, *sender, "send", str(brief), "--to", "bob", "--writes", root=inner) == 1
    assert "park hold --tree" in capsys.readouterr().err


def test_a_broken_lease_file_stops_the_write_check(
    project: Project, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    root, _worktree, folder = _write_repo(tmp_path)
    _enroll_in(project, root)
    (folder / "HOLDER").write_bytes(b"---\nharness: \xff\n---\n")
    brief = _sourceless_brief(root)
    capsys.readouterr()
    assert (
        _run(
            project,
            "--session-provider",
            "claude",
            "--session-id",
            "a",
            "send",
            str(brief),
            "--to",
            "bob",
            "--writes",
            root=root,
        )
        == 1
    )
    err = capsys.readouterr().err
    assert "Traceback" not in err and "lease" in err


def test_the_write_checks_run_on_every_send(project: Project, tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    root, _worktree, folder = _write_repo(tmp_path)
    _enroll_in(project, root)
    project.now = time.time()
    _hold_athlos(root, "a", root)
    brief = _sourceless_brief(root)
    argv = ("--session-provider", "claude", "--session-id", "a", "send", str(brief), "--to", "bob", "--writes")
    assert _run(project, *argv, root=root) == 0
    project.now += 1000  # past the inbox bound, so the repeat is asked again; the rung below is manual
    assert _run(project, *argv, root=root) == 3
    park.release_lease(folder)
    capsys.readouterr()
    assert _run(project, *argv, root=root) == 1
    assert "park hold --tree" in capsys.readouterr().err


def test_the_verbs_that_are_not_send_do_not_ask(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    assert _run(project, "send", str(project.brief), "--to", "bob") == 0
    identifier = _record(project)["id"]
    assert _run(project, "wait", identifier, "--timeout", "0") == 1
    _report(project)
    remarks = project.root / "remarks.txt"
    remarks.write_text("again\n", encoding="utf-8")
    assert _run(project, "return", identifier, "--remarks", str(remarks)) == 0
    _report(project)
    assert _run(project, "accept", identifier) == 0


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


# R16: a peer's card reaches it with every assignment


def test_the_line_names_the_card(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    assert _send(project) == 0
    assert "cards/bob.md" not in project.hc.calls("send")[-1][2]
    card = _state_dir(project) / "cards" / "bob.md"
    card.parent.mkdir(parents=True, exist_ok=True)
    card.write_text("show the whole output\n", encoding="utf-8")
    _report(project)
    remarks = project.root / "remarks.txt"
    remarks.write_text("again\n", encoding="utf-8")
    identifier = _record(project)["id"]
    assert _run(project, "return", identifier, "--remarks", str(remarks)) == 0
    line = project.hc.calls("send")[-1][2]
    written = project.brief.with_name(f"BRIEF-remarks-{identifier}-1.md")
    assert str(card) in line
    assert line.index(str(card)) < line.index(str(written))


def test_a_long_card_is_refused(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    card = _state_dir(project) / "cards" / "bob.md"
    card.parent.mkdir(parents=True, exist_ok=True)
    card.write_text("\n".join(f"line {n}" for n in range(41)), encoding="utf-8")
    capsys.readouterr()
    assert _send(project) == 1
    assert f"the card {card} holds 41 lines; the bound is 40" in capsys.readouterr().err
    assert project.hc.calls("send") == []
    assert _records(project) == []


# R18: the developer's word in the session reaches the head


def _fresh_report(project: Project, folder: str, body: str) -> str:
    """A new brief sent to the enrolled peer, its report written with ``body``; the assignment's id."""
    brief = project.add_brief(project.root, folder)
    assert _send(project, brief=brief) == 0
    (record,) = [item for item in _records(project) if item["brief"] == str(brief)]
    report = Path(record["report"])
    report.write_text(
        f"ACK {record['id']} {record['incarnation']}\n{body}\n=== REPORT READY {record['id']} ===\n",
        encoding="utf-8",
    )
    return record["id"]


def test_the_report_says_what_the_developer_said(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    rows = launch.evaluations_path(project.root)

    identifier = _fresh_report(project, "job1", REPORT_BODY)
    capsys.readouterr()
    assert _run(project, "accept", identifier) == 1
    assert 'names no "From the developer:" line' in capsys.readouterr().err
    assert _json(project, capsys, "status", identifier)[1]["state"] == "reported"
    assert not rows.exists()

    identifier = _fresh_report(project, "job2", REPORT_BODY + "\nFrom the developer:\n")
    capsys.readouterr()
    assert _run(project, "accept", identifier) == 1
    assert 'names no "From the developer:" line' in capsys.readouterr().err

    identifier = _fresh_report(project, "job3", REPORT_BODY + "\n```\nFrom the developer: none\n```\n")
    capsys.readouterr()
    assert _run(project, "accept", identifier) == 1
    assert 'names no "From the developer:" line' in capsys.readouterr().err

    broken = REPORT_BODY.replace("## Gates\n\n- pytest → exit 0\n", "")
    identifier = _fresh_report(project, "job4", broken)
    capsys.readouterr()
    assert _run(project, "accept", identifier) == 1
    err = capsys.readouterr().err
    assert "section Gates is missing" in err
    assert "From the developer:" not in err

    identifier = _fresh_report(project, "job5", REPORT_BODY + "\nFrom the developer: none\n")
    capsys.readouterr()
    assert _run(project, "accept", identifier) == 0
    assert capsys.readouterr().out == f"accepted {identifier}; nothing is committed\n"

    listed = REPORT_BODY + "\n- From the developer: keep the card\n* From the developer: show the output\n"
    identifier = _fresh_report(project, "job6", listed)
    capsys.readouterr()
    assert _run(project, "accept", identifier) == 0
    assert capsys.readouterr().out == (
        f"accepted {identifier}; nothing is committed\n"
        "the developer said: keep the card\n"
        "the developer said: show the output\n"
    )

    mixed = REPORT_BODY + "\nFrom the developer: none\nFrom the developer: do it\n"
    identifier = _fresh_report(project, "job7", mixed)
    capsys.readouterr()
    assert _run(project, "accept", identifier) == 0
    assert capsys.readouterr().out == f"accepted {identifier}; nothing is committed\nthe developer said: do it\n"

    assert len(launch.read_evaluations(rows)) == 3


def test_the_developer_line_reads_fences_by_the_commonmark_rule(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    rows = launch.evaluations_path(project.root)

    # A line of inline code opens no fence, so the good line below it counts.
    inline = REPORT_BODY + "\n``` `code` ``` more text\nFrom the developer: none\n"
    identifier = _fresh_report(project, "job8", inline)
    capsys.readouterr()
    assert _run(project, "accept", identifier) == 0
    assert capsys.readouterr().out == f"accepted {identifier}; nothing is committed\n"

    # A tilde fence hides its lines, as a backtick fence does.
    identifier = _fresh_report(project, "job9", REPORT_BODY + "\n~~~\nFrom the developer: none\n~~~\n")
    capsys.readouterr()
    assert _run(project, "accept", identifier) == 1
    assert 'names no "From the developer:" line' in capsys.readouterr().err

    # A closing fence is the same character and at least the opening's length.
    identifier = _fresh_report(project, "job10", REPORT_BODY + "\n````\n```\nFrom the developer: none\n````\n")
    capsys.readouterr()
    assert _run(project, "accept", identifier) == 1
    assert 'names no "From the developer:" line' in capsys.readouterr().err

    # An unclosed fence runs to the end of the report.
    identifier = _fresh_report(project, "job11", REPORT_BODY + "\n```\nFrom the developer: none\n")
    capsys.readouterr()
    assert _run(project, "accept", identifier) == 1
    assert 'names no "From the developer:" line' in capsys.readouterr().err

    # White space before a fence counts, at any depth, and trailing white space closes it.
    identifier = _fresh_report(project, "job12", REPORT_BODY + "\n   ```\nFrom the developer: none\n      ```   \n")
    capsys.readouterr()
    assert _run(project, "accept", identifier) == 1
    assert 'names no "From the developer:" line' in capsys.readouterr().err

    assert len(launch.read_evaluations(rows)) == 1


# R17: the fill and the advice, between assignments


def _ergon_brief(project: Project, ergon: str, step: str) -> Path:
    """A contract brief under ``meta/.ergon/<ergon>/<step>/``."""
    return project.add_brief(project.root, f"meta/.ergon/{ergon}/{step}")


def _peer_call(project: Project, tokens: int, *, name: str = "s1") -> None:
    """One Claude record of the peer's session: the assignment's ack in its own tool call, then the fill."""
    from common import transcripts

    record = _record(project)
    home = project.root / "claude-home"
    directory = home / "projects" / transcripts.munged_project_dir(project.root)
    directory.mkdir(parents=True, exist_ok=True)
    ack = f"ACK {record['id']} {record['incarnation']}"
    lines = [
        json.dumps(
            {
                "type": "assistant",
                "message": {
                    "model": "claude-x",
                    "content": [{"type": "tool_use", "name": "Write", "input": {"content": ack}}],
                },
            }
        ),
        json.dumps(
            {
                "type": "assistant",
                "message": {
                    "model": "claude-x",
                    "content": [{"type": "text", "text": "done"}],
                    "usage": {"input_tokens": tokens, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0},
                },
            }
        ),
    ]
    (directory / f"{name}.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    project.env["CLAUDE_CONFIG_DIR"] = str(home)


def _cared(project: Project, capsys: pytest.CaptureFixture[str], brief: Path) -> str:
    """Send, report, accept one assignment of ``brief``; it stands accepted."""
    _enroll(project, "bob", "claude", "--inbox")
    assert _send(project, brief=brief) == 0
    _report(project)
    identifier = _record(project)["id"]
    assert _run(project, "accept", identifier) == 0
    capsys.readouterr()
    return identifier


def test_care_follows_the_table(project: Project, capsys: pytest.CaptureFixture[str]):
    brief = _ergon_brief(project, "E1-x", "1")
    _cared(project, capsys, brief)
    same = _ergon_brief(project, "E1-x", "2")
    other = _ergon_brief(project, "E2-y", "1")

    _peer_call(project, 199_999)
    code, doc = _json(project, capsys, "care", "bob", "--next", str(same))
    assert (code, doc["advice"], doc["fill"], doc["window"], doc["threshold"]) == (0, "go on", 199_999, None, 200_000)
    assert doc["reason"] == "the fill is under the threshold"

    _peer_call(project, 200_000)
    code, doc = _json(project, capsys, "care", "bob", "--next", str(same))
    assert (code, doc["advice"]) == (0, "compact")
    assert doc["reason"] == "the head does it and asks the developer first when they may have written there"

    _peer_call(project, 199_999)
    code, doc = _json(project, capsys, "care", "bob", "--next", str(other))
    assert (code, doc["advice"], doc["reason"]) == (0, "clear", "the developer decides, each time")

    _peer_call(project, 200_000)
    code, doc = _json(project, capsys, "care", "bob", "--next", str(other))
    assert (code, doc["advice"]) == (0, "clear")

    # The advice changes nothing: the assignment still stands accepted.
    assert _status(project, capsys)["state"] == "accepted"


def test_an_unknown_fill_advises_nothing(project: Project, capsys: pytest.CaptureFixture[str]):
    brief = _ergon_brief(project, "E1-x", "1")
    identifier = _cared(project, capsys, brief)
    project.env["CLAUDE_CONFIG_DIR"] = str(project.root / "empty-home")
    same = _ergon_brief(project, "E1-x", "2")

    code, doc = _json(project, capsys, "care", "bob", "--next", str(same))
    assert code == 0
    assert (doc["fill"], doc["window"], doc["estimated"], doc["threshold"]) == (None, None, False, 200_000)
    assert doc["advice"] == "go on"
    assert doc["reason"] == "nothing is compacted without a known fill"

    assert _run(project, "care", "bob", "--next", str(same)) == 0
    out = capsys.readouterr().out
    assert out.startswith(f"bob: fill unknown (no session record of bob holds the acknowledgement of {identifier})")
    assert out.splitlines()[1] == "advice: go on — nothing is compacted without a known fill"

    code, doc = _json(project, capsys, "care", "bob")
    assert (code, doc["advice"]) == (0, "go on")
    assert doc["reason"] == "no next was given; nothing is compacted without a known fill"


def test_care_waits_while_an_assignment_is_open(project: Project, capsys: pytest.CaptureFixture[str]):
    brief = _ergon_brief(project, "E1-x", "1")
    _enroll(project, "bob", "claude", "--inbox")
    assert _send(project, brief=brief) == 0
    identifier = _record(project)["id"]
    project.env["CLAUDE_CONFIG_DIR"] = str(project.root / "empty-home")

    code, doc = _json(project, capsys, "care", "bob")
    assert code == 0
    assert doc["advice"] == "wait"
    assert identifier in doc["reason"]

    _report(project)
    assert _run(project, "accept", identifier) == 0
    code, doc = _json(project, capsys, "care", "bob")
    assert (code, doc["advice"]) == (0, "go on")


# R17.3 to R17.5, R18.1: the compact and clear acts, between assignments


def _care_file(project: Project, peer: str = "bob") -> Path:
    return _state_dir(project) / "care" / f"{peer}.json"


def _peer_call_path(project: Project) -> Path:
    from common import transcripts

    home = project.root / "claude-home"
    return home / "projects" / transcripts.munged_project_dir(project.root) / "s1.jsonl"


def _compact_record(project: Project, tokens: int) -> None:
    """Append a compaction boundary to the peer's record: the fill becomes an estimate of ``tokens``."""
    with _peer_call_path(project).open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps({"type": "system", "subtype": "compact_boundary", "compactMetadata": {"postTokens": tokens}})
            + "\n"
        )


def _terminal_peer(
    project: Project, tokens: int = 250_000, *, turn: int = 5, name: str = "bob", harness: str = "claude"
) -> Path:
    """A peer with a terminal, one accepted assignment, a kept turn count and a known fill."""
    project.hc.set({"t1": {**terminal(app="claude-code", state="idle"), "turn": turn}})
    _enroll(project, name, harness, "--terminal", "t1")
    brief = _ergon_brief(project, "E1-x", "1")
    assert _send(project, peer=name, brief=brief) == 0
    if tokens is not None:
        _peer_call(project, tokens)
    _report(project)
    assert _run(project, "accept", _record(project)["id"]) == 0
    return brief


def _settled(project: Project, capsys: pytest.CaptureFixture[str]) -> None:
    """Drain the setup's output and the fake hc's call log, so the act under test stands alone."""
    capsys.readouterr()
    (project.hc.folder / "calls.jsonl").unlink(missing_ok=True)


def _typed(project: Project, tokens: int) -> delivery.Adapter:
    """A wrapper adapter that types and appends a compaction to the peer's record."""

    def adapter(_endpoint, _line, _bound):
        _compact_record(project, tokens)
        return delivery.Attempt("wrapper", delivery.Result.SENT, "typed")

    return adapter


def test_no_care_during_an_assignment(project: Project, capsys: pytest.CaptureFixture[str]):
    brief = _ergon_brief(project, "E1-x", "1")
    _enroll(project, "bob", "claude", "--inbox")
    assert _send(project, brief=brief) == 0
    identifier = _record(project)["id"]
    for verb in ("compact", "clear"):
        assert _run(project, verb, "bob") == 1
        assert f"assignment {identifier} is open" in capsys.readouterr().err
    _report(project)
    for verb in ("compact", "clear"):
        assert _run(project, verb, "bob") == 1
        assert f"assignment {identifier} is open" in capsys.readouterr().err
    assert project.hc.calls("send") == []


def test_clear_needs_consent(project: Project, capsys: pytest.CaptureFixture[str]):
    _terminal_peer(project)
    _settled(project, capsys)
    for style in ("delegating", "controlling"):
        project.set_style(style)
        assert _run(project, "clear", "bob") == 1
        assert "clear always needs the developer's word" in capsys.readouterr().err
    assert project.hc.calls("send") == []


def test_an_unprobed_harness_is_handed(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project, "cx", "codex", "--terminal", "t1")
    capsys.readouterr()
    assert _run(project, "compact", "cx") == 3
    assert capsys.readouterr().out == (
        "handed: the developer types /compact into the session of cx between assignments\n"
    )
    _enroll(project, "other", "opencode", "--terminal", "t1")
    capsys.readouterr()
    assert _run(project, "clear", "other") == 3
    assert "no probed command" in capsys.readouterr().out
    _enroll(project, "plain", "claude", "--inbox")
    capsys.readouterr()
    assert _run(project, "compact", "plain") == 3
    assert capsys.readouterr().out == (
        "handed: the developer types /compact into the session of plain between assignments\n"
    )
    assert project.hc.calls("send") == []


def test_a_foreign_turn_asks_first(project: Project, capsys: pytest.CaptureFixture[str]):
    _terminal_peer(project)
    _settled(project, capsys)
    project.hc.set({"t1": {**terminal(app="claude-code", state="idle"), "turn": 6}})
    assert _run(project, "compact", "bob") == 1
    assert "turn count is 6, kept 5" in capsys.readouterr().err
    project.hc.set({"t1": {**terminal(app="claude-code", state="idle"), "turn": 4}})
    assert _run(project, "compact", "bob") == 1
    assert "turn count is 4, kept 5" in capsys.readouterr().err
    project.hc.set({"t1": terminal(app="claude-code", state="idle")})
    assert _run(project, "compact", "bob") == 1
    assert "turn count is none, kept 5" in capsys.readouterr().err
    _care_file(project).unlink()
    project.hc.set({"t1": {**terminal(app="claude-code", state="idle"), "turn": 5}})
    assert _run(project, "compact", "bob") == 1
    assert "turn count is 5, kept none" in capsys.readouterr().err
    assert project.hc.calls("send") == []


def test_the_care_acts_refuse_what_the_rest_refuses(project: Project, capsys: pytest.CaptureFixture[str]):
    project.env["AKMON_ACTOR"] = "autonomous"
    for verb in ("compact", "clear"):
        assert _run(project, verb, "bob") == 1
        assert "autonomous" in capsys.readouterr().err
    del project.env["AKMON_ACTOR"]
    for verb in ("compact", "clear"):
        assert _run(project, verb, "no such name!") == 2
        assert "is not 1-32" in capsys.readouterr().err
        assert _run(project, verb, "nobody") == 1
        assert "nobody is not enrolled" in capsys.readouterr().err


def test_a_terminal_that_changed_refuses_the_act(project: Project, capsys: pytest.CaptureFixture[str]):
    _terminal_peer(project)
    _settled(project, capsys)
    project.hc.set({"t1": {**terminal(app="claude-code", state="idle", pid=999), "turn": 5}})
    for verb in ("compact", "clear"):
        assert _run(project, verb, "bob") == 1
        assert "now runs another session" in capsys.readouterr().err
    project.hc.set({})
    assert _run(project, "compact", "bob") == 1
    assert "cannot be identified" in capsys.readouterr().err
    assert project.hc.calls("send") == []


def test_compact_asks_under_controlling_and_unknown_fill(project: Project, capsys: pytest.CaptureFixture[str]):
    _terminal_peer(project)
    _settled(project, capsys)
    project.set_style("controlling")
    assert _run(project, "compact", "bob") == 1
    err = capsys.readouterr().err
    assert "controlling style: nothing is typed" in err
    assert "Would type /compact into the session of bob" in err
    project.set_style("delegating")
    project.env["CLAUDE_CONFIG_DIR"] = str(project.root / "empty-home")
    assert _run(project, "compact", "bob") == 1
    assert "the fill of bob is unknown" in capsys.readouterr().err
    assert project.hc.calls("send") == []


def test_a_busy_session_defers_the_act(project: Project, capsys: pytest.CaptureFixture[str]):
    _terminal_peer(project)
    _settled(project, capsys)
    project.hc.set({"t1": {**terminal(app="claude-code", state="working"), "turn": 5}})
    assert _run(project, "compact", "bob") == 4
    assert capsys.readouterr().out == "the session is busy or waits for an answer; nothing was typed\n"
    assert project.hc.calls("send") == []


def test_compact_types_and_watches_the_record(project: Project, capsys: pytest.CaptureFixture[str]):
    # The clock stands in 2026, so the old clear below is earlier than the delivery and is not a clear.
    project.now = 1_767_225_600.0
    _terminal_peer(project)
    _care_file(project).write_text('{"turn": 5, "cleared_at": "2020-01-01T00:00:00+00:00"}\n', encoding="utf-8")
    capsys.readouterr()
    assert _run(project, "compact", "bob", adapters={"wrapper": _typed(project, 12_000)}) == 0
    assert capsys.readouterr().out == (
        "typed /compact into the session of bob between two turns\nfill 250000 → 12000 (estimate)\n"
    )
    assert project.now == 1_767_225_600.0
    assert json.loads(_care_file(project).read_text()) == {"turn": 5, "cleared_at": "2020-01-01T00:00:00+00:00"}


def test_compact_that_sees_no_compaction(project: Project, capsys: pytest.CaptureFixture[str]):
    _terminal_peer(project)

    def adapter(_endpoint, _line, _bound):
        return delivery.Attempt("wrapper", delivery.Result.SENT, "typed")

    capsys.readouterr()
    assert _run(project, "compact", "bob", adapters={"wrapper": adapter}) == 1
    assert capsys.readouterr().out == "typed /compact into the session of bob; the record shows no compaction yet\n"
    assert project.now == 1_000_000.0 + 120
    assert json.loads(_care_file(project).read_text())["turn"] == 5


def test_clear_types_and_care_reads_the_stamp(project: Project, capsys: pytest.CaptureFixture[str]):
    _terminal_peer(project)
    _settled(project, capsys)
    assert _run(project, "clear", "bob", "--confirmed") == 0
    assert (
        capsys.readouterr().out
        == "typed /clear into the session of bob; the fill is known again after the next assignment\n"
    )
    care = json.loads(_care_file(project).read_text())
    assert care["turn"] == 5
    assert care["cleared_at"]

    same = _ergon_brief(project, "E1-x", "2")
    other = _ergon_brief(project, "E2-y", "1")
    identifier = _record(project)["id"]
    code, doc = _json(project, capsys, "care", "bob", "--next", str(other))
    assert (code, doc["advice"], doc["fill"], doc["estimated"]) == (0, "go on", None, False)
    assert doc["reason"] == (
        "the session was cleared since the last assignment; every next brief starts with a known fill"
    )
    assert _run(project, "care", "bob") == 0
    assert capsys.readouterr().out.startswith(f"bob: fill unknown (cleared since the assignment {identifier})")
    code, doc = _json(project, capsys, "care", "bob", "--next", str(same))
    assert (code, doc["advice"]) == (0, "go on")

    # The wait rule still comes first: a new open assignment makes the advice wait.
    brief3 = _ergon_brief(project, "E1-x", "3")
    assert _send(project, brief=brief3) == 0
    code, doc = _json(project, capsys, "care", "bob")
    assert doc["advice"] == "wait"


def test_accept_keeps_the_count(project: Project, capsys: pytest.CaptureFixture[str]):
    project.hc.set({"t1": {**terminal(app="claude-code", state="idle"), "turn": 5}})
    _enroll(project, "bob", "claude", "--terminal", "t1")
    assert _send(project) == 0
    _report(project)
    assert _run(project, "accept", _record(project)["id"]) == 0
    assert json.loads(_care_file(project).read_text()) == {"turn": 5, "cleared_at": ""}

    # A peer with no terminal keeps null.
    _enroll(project, "carol", "claude", "--inbox")
    brief2 = _ergon_brief(project, "E1-x", "2")
    assert _send(project, peer="carol", brief=brief2) == 0
    carol = next(row for row in _records(project) if row["peer"] == "carol")
    _report(project, record=carol)
    assert _run(project, "accept", carol["id"]) == 0
    assert json.loads(_care_file(project, "carol").read_text()) == {"turn": None, "cleared_at": ""}

    # The wrapper does not answer: null is kept and the acceptance succeeds all the same.
    project.env["PATH"] = "/nowhere"
    brief3 = _ergon_brief(project, "E1-x", "3")
    assert _send(project, brief=brief3) == 3
    bob = next(row for row in _records(project) if row["peer"] == "bob" and row["brief"] == str(brief3))
    _report(project, record=bob)
    assert _run(project, "accept", bob["id"]) == 0
    assert json.loads(_care_file(project).read_text()) == {"turn": None, "cleared_at": ""}


def test_a_broken_care_file_is_refused(project: Project, capsys: pytest.CaptureFixture[str]):
    _terminal_peer(project)
    _settled(project, capsys)
    _care_file(project).write_text("{broken", encoding="utf-8")
    for args in (["care", "bob"], ["compact", "bob"], ["clear", "bob", "--confirmed"]):
        assert _run(project, *args) == 1
        assert "not a usable record" in capsys.readouterr().err
    assert project.hc.calls("send") == []


def test_enrolling_again_removes_the_care_file(project: Project, capsys: pytest.CaptureFixture[str]):
    _terminal_peer(project)
    assert _care_file(project).is_file()
    assert _run(project, "enroll", "bob", "--harness", "claude", "--terminal", "t1", "--replace") == 0
    assert not _care_file(project).exists()


# Round 2: the seven defects of the remarks


def test_compact_after_a_clear_asks_and_never_watches(project: Project, capsys: pytest.CaptureFixture[str]):
    _terminal_peer(project)
    assert _run(project, "clear", "bob", "--confirmed") == 0
    _settled(project, capsys)
    # Without the word the fill reads unknown — cleared since — so the compact asks.
    assert _run(project, "compact", "bob") == 1
    assert "the fill of bob is unknown" in capsys.readouterr().err
    # With the word it types, does not watch, keeps the count, and shows no compaction at once.
    assert _run(project, "compact", "bob", "--confirmed") == 1
    assert capsys.readouterr().out == "typed /compact into the session of bob; the record shows no compaction yet\n"
    assert project.now == 1_000_000.0
    assert json.loads(_care_file(project).read_text())["turn"] == 5


def test_a_cleared_old_compaction_is_never_the_new_one(project: Project, capsys: pytest.CaptureFixture[str]):
    _terminal_peer(project)
    _compact_record(project, 9000)
    assert _run(project, "clear", "bob", "--confirmed") == 0
    _settled(project, capsys)
    assert _run(project, "compact", "bob", "--confirmed") == 1
    out = capsys.readouterr().out
    assert "shows no compaction yet" in out
    assert "9000" not in out
    assert project.now == 1_000_000.0  # the old record is never watched


def test_an_act_and_a_send_exclude_each_other(project: Project, capsys: pytest.CaptureFixture[str]):
    _terminal_peer(project)
    _settled(project, capsys)
    refused: list[int] = []

    def adapter(_endpoint, _line, _bound):
        # While the send delivers, an act must be refused.
        refused.append(_run(project, "compact", "bob"))
        return delivery.Attempt("wrapper", delivery.Result.SENT, "typed")

    brief2 = _ergon_brief(project, "E1-x", "2")
    assert _run(project, "send", str(brief2), "--to", "bob", adapters={"wrapper": adapter}) == 0
    assert refused == [1]
    # A send while an act holds the peer's lock is refused and writes no assignment.
    lock = _state_dir(project) / "locks" / f"{hashlib.sha256(b'bob').hexdigest()[:16]}.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("1\n", encoding="utf-8")
    brief3 = _ergon_brief(project, "E1-x", "3")
    before = len(_records(project))
    assert _run(project, "send", str(brief3), "--to", "bob") == 1
    assert "another route command holds" in capsys.readouterr().err
    assert len(_records(project)) == before


def test_accept_succeeds_when_the_count_cannot_be_kept(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project, "bob", "claude", "--terminal", "t1")
    project.hc.set({"t1": {**terminal(app="claude-code", state="idle"), "turn": 5}})
    assert _send(project) == 0
    _report(project)
    identifier = _record(project)["id"]
    (_state_dir(project) / "care").write_text("", encoding="utf-8")
    capsys.readouterr()
    assert _run(project, "accept", identifier) == 0
    out = capsys.readouterr().out
    assert out.startswith(f"accepted {identifier}; nothing is committed\n")
    assert f"the terminal's turn count was not kept: {_state_dir(project) / 'care' / 'bob.json'}" in out


def test_a_harness_named_like_a_member_is_handed_blank(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project, "ctor", "constructor", "--inbox")
    capsys.readouterr()
    assert _run(project, "compact", "ctor") == 3
    assert "no probed command" in capsys.readouterr().out


def test_a_kept_turn_spelled_as_a_float_counts(project: Project, capsys: pytest.CaptureFixture[str]):
    _terminal_peer(project)
    _care_file(project).write_text('{"turn": 5.0, "cleared_at": ""}\n', encoding="utf-8")
    _settled(project, capsys)
    assert _run(project, "compact", "bob", adapters={"wrapper": _typed(project, 12_000)}) == 0


@pytest.mark.parametrize(
    "cleared",
    ["2026-02-01", "2026-02-01T00:00:00", "Sun, 01 Feb 2026 00:00:00 GMT", "x 1", "2026", "2026-02-30T00:00:00+00:00"],
)
def test_a_cleared_at_outside_the_stamp_form_is_broken(
    project: Project, capsys: pytest.CaptureFixture[str], cleared: str
):
    _terminal_peer(project)
    _care_file(project).write_text(json.dumps({"turn": 5, "cleared_at": cleared}), encoding="utf-8")
    assert _run(project, "care", "bob") == 1
    assert "not a usable record" in capsys.readouterr().err


def test_a_deep_care_file_is_broken(project: Project, capsys: pytest.CaptureFixture[str]):
    _terminal_peer(project)
    _care_file(project).write_text("[" * 20000, encoding="utf-8")
    assert _run(project, "care", "bob") == 1
    assert "not a usable record" in capsys.readouterr().err


def test_a_count_past_the_double_bound_is_no_count(project: Project, capsys: pytest.CaptureFixture[str]):
    _terminal_peer(project)
    project.hc.set({"t1": {**terminal(app="claude-code", state="idle"), "turn": 9007199254740993}})
    _settled(project, capsys)
    assert _run(project, "compact", "bob") == 1
    assert "turn count is none, kept 5" in capsys.readouterr().err


# Round 3: the three lock-order defects of the second remarks


def test_an_assignment_written_while_the_act_takes_the_lock_is_seen(project: Project, capsys, monkeypatch):
    _terminal_peer(project)
    _settled(project, capsys)
    real_locked = route._locked
    fired = False

    @contextlib.contextmanager
    def locked_spy(context, key):
        nonlocal fired
        if not fired:
            fired = True
            row = {**_record(project), "id": "call-aaaaaaaaaa", "closed": ""}
            (_state_dir(project) / "assignments" / "call-aaaaaaaaaa.json").write_text(json.dumps(row), encoding="utf-8")
        with real_locked(context, key) as held:
            yield held

    monkeypatch.setattr(route, "_locked", locked_spy)
    assert _run(project, "compact", "bob") == 1
    assert "is open" in capsys.readouterr().err
    assert project.hc.calls("send") == []


def test_accept_under_a_held_lock_leaves_no_row(project: Project, capsys):
    _enroll(project, "bob", "claude", "--terminal", "t1")
    project.hc.set({"t1": {**terminal(app="claude-code", state="idle"), "turn": 5}})
    assert _send(project) == 0
    _report(project)
    identifier = _record(project)["id"]
    lock = _state_dir(project) / "locks" / f"{hashlib.sha256(b'bob').hexdigest()[:16]}.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("1\n", encoding="utf-8")
    assert _run(project, "accept", identifier) == 1
    assert "another route command holds" in capsys.readouterr().err
    evaluations = project.root / "_aitna" / ".local" / "dispatch-evaluations.jsonl"
    assert not evaluations.exists()
    assert _record(project)["closed"] == ""
    assert not _care_file(project).exists()
    lock.unlink()
    capsys.readouterr()
    assert _run(project, "accept", identifier) == 0
    assert len(evaluations.read_text(encoding="utf-8").splitlines()) == 1
    assert _record(project)["closed"] == "accepted"
    assert json.loads(_care_file(project).read_text())["turn"] == 5


def test_return_under_a_held_lock_leaves_no_remarks(project: Project, capsys):
    _enroll(project, "bob", "claude", "--terminal", "t1")
    assert _send(project) == 0
    _report(project)
    identifier = _record(project)["id"]
    remarks = project.root / "m.md"
    remarks.write_text("1. fix", encoding="utf-8")
    lock = _state_dir(project) / "locks" / f"{hashlib.sha256(b'bob').hexdigest()[:16]}.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text("1\n", encoding="utf-8")
    assert _run(project, "return", identifier, "--remarks", str(remarks)) == 1
    assert "another route command holds" in capsys.readouterr().err
    assert not list((project.root / "job").glob("*-remarks-*"))
    assert _record(project)["incarnation"] == 1
    assert _record(project)["closed"] == ""
    lock.unlink()
    capsys.readouterr()
    assert _run(project, "return", identifier, "--remarks", str(remarks)) == 0
    assert len(list((project.root / "job").glob("*-remarks-*"))) == 1
    assert _record(project)["incarnation"] == 2


def test_the_card_is_read_once_in_a_send(project: Project, capsys: pytest.CaptureFixture[str]):
    _enroll(project)
    card = _state_dir(project) / "cards" / "bob.md"
    card.parent.mkdir(parents=True, exist_ok=True)
    card.write_text("one line\n", encoding="utf-8")
    sent: list[str] = []

    def adapter(_endpoint, line, _bound):
        """Deliver, and change the card while delivering: the sent line was built before this."""
        sent.append(line)
        card.write_text("\n".join(f"line {n}" for n in range(50)), encoding="utf-8")
        return delivery.Attempt("wrapper", delivery.Result.SENT, "typed")

    capsys.readouterr()
    code = _run(project, "send", str(project.brief), "--to", "bob", "--json", adapters={"wrapper": adapter})
    document = json.loads(capsys.readouterr().out)
    assert code == 0
    assert document["line"] == sent[0]
