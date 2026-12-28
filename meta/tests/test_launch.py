"""Unit tests for the launch layer (``tools/model_routing/launch.py``) and its consumers' agreement.

The module is the spec of its JavaScript twin (``js/tools/model_routing/launch.mjs``): the same
input gives the same answer on both sides (ADR 0020 D01). No test starts a real carrier.
"""

from __future__ import annotations

import dataclasses
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

_AKMON = next(
    parent for parent in Path(__file__).resolve().parents if (parent / "hooks").is_dir() and (parent / "bin").is_dir()
)
_ROUTING_DIR = _AKMON / "tools" / "model_routing"
if str(_ROUTING_DIR) not in sys.path:
    sys.path.insert(0, str(_ROUTING_DIR))

import dispatch  # noqa: E402
import launch  # noqa: E402
import routing  # noqa: E402
import second_opinion  # noqa: E402

REGISTRY = json.loads((_ROUTING_DIR / "registry.json").read_text(encoding="utf-8"))


def _project(tmp_path: Path) -> Path:
    """A project root whose resolved aliases map the codex alias ``sol`` to a concrete id."""
    root = tmp_path / "project"
    root.mkdir()
    (root / "AGENTS.md").write_text("# project\n", encoding="utf-8")
    aliases = routing.local_aliases_path(root)
    aliases.parent.mkdir(parents=True, exist_ok=True)
    aliases.write_text(
        json.dumps({"codex": {"source": "test", "client": None, "aliases": {"sol": "gpt-6.1-sol"}}}),
        encoding="utf-8",
    )
    return root


@pytest.mark.parametrize(
    "target",
    ["claude:opus@max", "codex:sol@high", "codex:default@high", "pi:default@high", "qwen:default", "claude"],
)
def test_same_argv_for_both_consumers(tmp_path: Path, capsys: pytest.CaptureFixture[str], target: str):
    root = _project(tmp_path)
    assert (
        dispatch.main(
            [
                *["--project-root", str(root), "select", "--operation", "review", "--mode", "explicit"],
                *["--explicit", target, "--dry-run"],
            ]
        )
        == 0
    )
    dispatch_argv = capsys.readouterr().out.splitlines()[-1]
    pack = tmp_path / "pack.md"
    pack.write_text("material", encoding="utf-8")
    argv = ["--project-root", str(root), "--session-provider", "other", "--provider", target, "--dry-run"]
    assert second_opinion.main([*argv, "--gate", "code-verify", "--gate-pack", str(pack)]) == 0
    opinion_argv = capsys.readouterr().out.splitlines()[0]
    row = REGISTRY["providers"][target.partition(":")[0]]
    if row.get("prompt") == "stdin":
        assert opinion_argv == dispatch_argv
    else:
        assert opinion_argv.startswith(dispatch_argv + " ")


#: The ways the ``model@effort`` grammar is split: a second reader of the grammar would use one of them.
_GRAMMAR_SPLITS = re.compile(r"""partition\(\s*["']@["']|\.split\(\s*["']@["']|[iI]ndexOf\(\s*["']@["']""")

#: Files that split on ``@`` for a DIFFERENT grammar, each named with the grammar it parses (never a
#: silent allowlist: a file that starts parsing ``carrier:model@effort`` must leave this list).
_OTHER_GRAMMARS = {
    # the ``packageManager`` field and an npm ``name@version`` spec: the manager name before the ``@``
    "js/akmon/_init.mjs",
    "js/akmon/_update.mjs",
    # a proxy server value ``user:password@host``: the userinfo before the LAST ``@`` of a segment
    "js/tools/browser/proxy.mjs",
}


def _grammar_readers() -> set[str]:
    """The source files, as root-relative POSIX paths, that split a string on ``@``."""
    sources = [
        path
        for directory in ("bin", "common", "tools", "hooks", "src")
        for path in sorted((_AKMON / directory).rglob("*.py"))
    ]
    sources += [
        path
        for path in sorted((_AKMON / "js").rglob("*.mjs"))
        if "node_modules" not in path.parts and not path.name.endswith(".test.mjs")
    ]
    return {
        path.relative_to(_AKMON).as_posix()
        for path in sources
        if _GRAMMAR_SPLITS.search(path.read_text(encoding="utf-8"))
    }


def test_grammar_has_one_owner():
    owners = {"common/model_ref.py", "js/common/model_ref.mjs"}
    assert _grammar_readers() - _OTHER_GRAMMARS == owners
    for name in sorted(_OTHER_GRAMMARS):
        assert (_AKMON / name).is_file(), f"{name} is listed as another grammar but does not exist"
        assert name in _grammar_readers(), f"{name} no longer splits on '@'; drop it from _OTHER_GRAMMARS"
    for name in ("parse_target", "provider_refusal"):
        assert name not in (_ROUTING_DIR / "dispatch.py").read_text(encoding="utf-8")
    for name in ("parseTarget", "providerRefusal"):
        text = (_AKMON / "js" / "tools" / "model_routing" / "dispatch.mjs").read_text(encoding="utf-8")
        assert name not in text
    for importer in ("bin/verify.py", "tools/model_routing/routing.py"):
        assert "model_ref" in (_AKMON / importer).read_text(encoding="utf-8"), importer
    for importer in ("js/bin/verify.mjs", "js/tools/model_routing/routing.mjs"):
        assert "common/model_ref.mjs" in (_AKMON / importer).read_text(encoding="utf-8"), importer


def test_a_write_launch_is_refused_until_a_carrier_declares_a_fence():
    with pytest.raises(routing.LaunchModeError, match="offered read-only"):
        routing.carrier_command(REGISTRY, "claude", None, mode="write-in-worktree")
    with pytest.raises(routing.LaunchModeError, match="unknown launch mode 'sideways'"):
        routing.carrier_command(REGISTRY, "claude", None, mode="sideways")


def test_build_command_replaces_an_alias_and_keeps_the_prompt_last(tmp_path: Path):
    root = _project(tmp_path)
    stored = routing.read_model_aliases(root)
    target = routing.launch_target(REGISTRY, "codex:sol@high", root)
    command = launch.build_command(REGISTRY, stored, target, root, prompt="hello")
    assert command[-1] == "hello"
    assert "gpt-6.1-sol" in command


def test_run_captures_stdout_then_stderr_and_the_exit_status(tmp_path: Path):
    code = "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"
    completed = launch.run([sys.executable, "-c", code], tmp_path, {})
    assert completed == launch.Completed("out\n\n[stderr]\nerr", 3)


def test_run_feeds_stdin_text_and_decodes_bad_bytes(tmp_path: Path):
    code = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read() + b'\\xff\\r\\n')"
    completed = launch.run([sys.executable, "-c", code], tmp_path, {}, "hi")
    assert completed.output == "hi�"


def test_run_reports_a_command_that_cannot_start(tmp_path: Path):
    with pytest.raises(OSError):
        launch.run(["no-such-carrier-binary"], tmp_path, {})


# --------------------------------------------------------------------------------------
# A85.2: the write fence (R2), the substitution notice (R6), the report and the stage block (R8)
# --------------------------------------------------------------------------------------

ERGON = "C5-alpha"


@pytest.fixture(autouse=True)
def _isolated_git(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep git inside the test's own folder: no outer repository, no inherited git environment."""
    for variable in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))


def _declare_carrier(root: Path, **row: object) -> None:
    """Declare the carrier ``fake`` in the project's local overlay: a command that answers from a file."""
    overlay = routing.local_overlay_path(root)
    overlay.parent.mkdir(parents=True, exist_ok=True)
    overlay.write_text(json.dumps({"providers": {"fake": row}}), encoding="utf-8")


def _answering(answer: Path) -> list[str]:
    """The argv of a fake carrier that prints the file ``answer`` and ignores its prompt."""
    return ["sh", "-c", 'cat "$0"', str(answer)]


def _main_checkout(tmp_path: Path) -> Path:
    """A project that is a git main checkout with an ergon ``C5-alpha`` holding athlos 1 (one commit)."""
    root = tmp_path / "project"
    (root / "_aitna" / ".ergon" / ERGON / "1").mkdir(parents=True)
    (root / "AGENTS.md").write_text("# agents\n", encoding="utf-8")
    _git(root, "init", "-q")
    _git(root, "add", "AGENTS.md")
    _git(root, "commit", "-q", "-m", "init")
    return root


def _git(cwd: Path, *args: str) -> None:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid"}
    env |= {"GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, env=env)


def _job_worktree(root: Path, *, lease: bool = True) -> Path:
    """The job worktree of athlos C5.1 of the main checkout ``root``; ``lease`` off leaves its lease untaken."""
    worktree = root / ".worktrees" / f"{ERGON}.1"
    _git(root, "worktree", "add", "-q", str(worktree), "-b", f"_aitna/{ERGON}.1")
    if lease:
        holder = launch.park.Holder(
            harness="", session_id="", machine=launch.park._machine_label(), worktree=str(worktree)
        )
        folder = root / "_aitna" / ".ergon" / ERGON / "1"
        launch.park.acquire_lease(folder, holder, launch.park._texts(), launch.lease_context(time.time()))
    return worktree


def _write_select(root: Path, target: str, *extra: str) -> list[str]:
    """The command line of a write-capable ``dispatch select`` of ``target`` in ``root``."""
    argv = ["--project-root", str(root), "select", "--operation", "implement", "--mode", "explicit"]
    return [*argv, "--explicit", target, "--write", *extra]


def test_write_launch_refused_outside_worktree(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    root = _main_checkout(tmp_path)
    _declare_carrier(root, argv=["true"], write_fence=["true"])
    assert dispatch.main(_write_select(root, "fake")) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "only in a job worktree" in captured.err
    assert ".worktrees/<ergon>-<name>.<n>" in captured.err
    registry = routing.load_registry(_AKMON, root)
    with pytest.raises(routing.LaunchModeError, match="only in a job worktree"):
        launch.check_write_launch(registry, "fake", root, launch.lease_context(time.time()))


def test_headless_write_still_needs_a_worktree(tmp_path: Path):
    """R2.3: the sender holds the main checkout, and a headless launch that writes is refused as before."""
    root = _main_checkout(tmp_path)
    folder = root / "_aitna" / ".ergon" / ERGON / "1"
    holder = launch.park.Holder("claude", "s1", launch.park._machine_label(), str(root))
    launch.park.acquire_lease(folder, holder, launch.park._texts(), launch.lease_context(time.time()))
    _declare_carrier(root, argv=["true"], write_fence=["true"])
    registry = routing.load_registry(_AKMON, root)
    request = launch.CallRequest("call-0123456789", "implement", routing.LaunchTarget("fake", None, None), "do it")
    with pytest.raises(routing.LaunchModeError, match="only in a job worktree"):
        launch.call(dataclasses.replace(request, mode=routing.WRITE_MODE), registry, {}, _site(root))


def test_write_launch_needs_the_lease_of_its_athlos(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    root = _main_checkout(tmp_path)
    worktree = _job_worktree(root, lease=False)
    _declare_carrier(worktree, argv=["true"], write_fence=["true"])
    assert dispatch.main(_write_select(worktree, "fake")) == 2
    assert "no live lease of it names this worktree (no lease)" in capsys.readouterr().err
    folder = root / "_aitna" / ".ergon" / ERGON / "1"
    other = launch.park.Holder("", "", launch.park._machine_label(), str(root / ".worktrees" / "elsewhere"))
    launch.park.acquire_lease(folder, other, launch.park._texts(), launch.lease_context(time.time()))
    assert dispatch.main(_write_select(worktree, "fake")) == 2
    assert "elsewhere" in capsys.readouterr().err


def test_write_launch_runs_in_its_job_worktree(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    root = _main_checkout(tmp_path)
    worktree = _job_worktree(root)
    _declare_carrier(worktree, argv=["sh", "-c", "echo read"], write_fence=["sh", "-c", "echo write"])
    assert dispatch.main(_write_select(worktree, "fake", "--dry-run")) == 0
    assert capsys.readouterr().out.splitlines()[-1] == "sh -c echo write"
    registry = routing.load_registry(_AKMON, worktree)
    found = launch.check_write_launch(registry, "fake", worktree, launch.lease_context(time.time()))
    assert (found.ergon_id, found.number, found.unit) == ("C5", 1, "C5.1")


def test_unfenced_carrier_read_only(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    root = _main_checkout(tmp_path)
    worktree = _job_worktree(root)
    for place in (root, worktree):
        assert dispatch.main(_write_select(place, "codex:sol")) == 2
        err = capsys.readouterr().err
        assert "provider 'codex' declares no write fence, so it is offered read-only" in err
        assert "cannot be fenced to a worktree" in err
    for bad in ("not a list", [], ["true", ""]):
        _declare_carrier(worktree, argv=["true"], write_fence=bad)
        assert dispatch.main(_write_select(worktree, "fake")) == 2
        assert "write_fence that is not a non-empty list of non-empty strings" in capsys.readouterr().err


def test_a_write_call_carries_the_actor_and_runs_in_the_worktree(tmp_path: Path):
    root = _main_checkout(tmp_path)
    worktree = _job_worktree(root)
    script = 'printf "%s|%s|%s" "$AKMON_ACTOR" "${AKMON_RUN_BRANCH:-none}" "$(pwd -P)"'
    _declare_carrier(worktree, argv=["true"], write_fence=["sh", "-c", script, "fake"])
    registry = routing.load_registry(_AKMON, worktree)
    site = _site(worktree, env={"AKMON_ACTOR": "developer", "AKMON_RUN_BRANCH": "stale"})
    site = dataclasses.replace(site, actor=launch.Actor.AUTONOMOUS, run_branch="agent/C5-x")
    request = launch.CallRequest("call-w1", "implement", routing.LaunchTarget("fake", None, None), "do it", "engineer")
    result = launch.call(dataclasses.replace(request, mode=routing.WRITE_MODE), registry, {}, site)
    assert result.report.read_text(encoding="utf-8") == f"autonomous|agent/C5-x|{worktree.resolve()}\n"
    _declare_carrier(root, argv=["true"], write_fence=["true"])
    with pytest.raises(routing.LaunchModeError, match="only in a job worktree"):
        launch.call(
            dataclasses.replace(request, call_id="call-w2", mode=routing.WRITE_MODE),
            routing.load_registry(_AKMON, root),
            {},
            _site(root),
        )


def _site(root: Path, *, env: dict[str, str] | None = None) -> launch.Site:
    """Where a fake call runs: ``root``, with the report directory and the rows file under it."""
    return launch.Site(
        root=root,
        report_dir=root / ".fake" / "launch",
        evaluations=launch.evaluations_path(root),
        env=env or {},
        lease=launch.lease_context(time.time()),
    )


def test_substitution_notice():
    own = launch.substitution_notice("claude", "claude", "sonnet", "dispatch x was named")
    assert own is None
    assert launch.substitution_notice(None, "codex", "sol", "reason") is None
    line = launch.substitution_notice("claude", "codex", "sol", "dispatch review-codex-auditor was named")
    assert line == (
        "launch: codex (model sol) serves in place of the session's own claude: dispatch review-codex-auditor was named"
    )
    assert "model unknown" in (launch.substitution_notice("claude", "codex", None, "r") or "")
    assert launch.substitution_reason("explicit", "-", "codex:sol@high") == "codex:sol@high was named explicitly"


def test_substitution_is_disclosed_by_the_dispatch(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    root = _project(tmp_path)
    base = ["--project-root", str(root), "select", "--operation", "review"]
    assert dispatch.main([*base, "--mode", "explicit", "--explicit", "codex:sol", "--session-provider", "claude"]) == 0
    captured = capsys.readouterr()
    assert captured.err == (
        "launch: codex (model sol) serves in place of the session's own claude: codex:sol was named explicitly\n"
    )
    assert captured.out == "explicit:codex:sol codex:sol\n"
    assert (
        dispatch.main([*base, "--mode", "explicit", "--explicit", "claude:opus", "--session-provider", "claude"]) == 0
    )
    assert capsys.readouterr().err == ""
    assert dispatch.main([*base, "--mode", "off", "--session-provider", "claude"]) == 0
    assert capsys.readouterr().err == ""
    assert (
        dispatch.main([*base, "--mode", "named", "--id", "review-codex-auditor", "--session-provider", "claude"]) == 0
    )
    assert capsys.readouterr().err.endswith("dispatch review-codex-auditor was named\n")


def _fake_registry(root: Path, answer: Path) -> dict:
    _declare_carrier(root, argv=_answering(answer))
    return routing.load_registry(_AKMON, root)


def test_report_written_and_named(tmp_path: Path):
    root = tmp_path / "project"
    root.mkdir()
    answer = tmp_path / "answer.txt"
    answer.write_text("the review says: fine\n", encoding="utf-8")
    registry = _fake_registry(root, answer)
    request = launch.CallRequest("call-r1", "review", routing.LaunchTarget("fake", None, None), "look", "auditor")
    site = _site(root)
    result = launch.call(request, registry, {}, site)
    assert result.report == root / ".fake" / "launch" / "call-r1.md"
    assert result.report.read_text(encoding="utf-8") == "the review says: fine\n"
    assert result.returncode == 0
    assert result.checkpoint is None
    assert [row.call_id for row in launch.read_evaluations(site.evaluations)] == ["call-r1"]
    with pytest.raises(FileExistsError, match="call-r1"):
        launch.call(request, registry, {}, site)
    assert len(launch.read_evaluations(site.evaluations)) == 1
    assert launch.new_call_id() != launch.new_call_id()


REPORT = """\
## Files changed
- tools/x.py

## Public signatures changed
none

## Tests changed
- meta/tests/test_x.py

## Accept-when
| id | status | test |
|---|---|---|
| R1.1 | green | test_a |

## Decisions
none

## Out-of-scope findings
- none

## Gates
- pytest -> exit 0

## Commit
abc1234

## For the orchestrator
Done.
"""

CHECKPOINT = """\
---
session: whatever
harness: pi
model: pi-test-1
unit: —
state: done
next: report to the head
---

## Goal

Review the diff

## Decisions

- D-X a -> ADR 0034/D09

## Open

_none_

## Next

hand back

## Continue

Read the report.
"""


def _block(report: str = REPORT, checkpoint_text: str = CHECKPOINT) -> str:
    fences = routing.launch_texts()["block"]
    parts = [fences["begin"], report.rstrip("\n"), fences["checkpoint"], checkpoint_text.rstrip("\n"), fences["end"]]
    return "I looked at it.\n" + "\n".join(parts) + "\n"


def _stage_request(call_id: str) -> launch.CallRequest:
    return launch.CallRequest(
        call_id,
        "review",
        routing.LaunchTarget("fake", None, "high"),
        "stage brief",
        "auditor",
        expects_block=True,
        unit="C5.1",
        parent="_aitna/.ergon/C5-alpha/sessions/head.md",
    )


def test_read_only_block_written(tmp_path: Path):
    root = _main_checkout(tmp_path)
    answer = tmp_path / "answer.txt"
    answer.write_text(_block(), encoding="utf-8")
    _declare_carrier(root, argv=_answering(answer), efforts={"flag": "--effort {effort}", "levels": ["high"]})
    registry = routing.load_registry(_AKMON, root)
    site = _site(root)
    result = launch.call(_stage_request("call-s1"), registry, {}, site)
    assert result.report.read_text(encoding="utf-8") == REPORT
    assert result.checkpoint == root.resolve() / "_aitna" / ".ergon" / ERGON / "sessions" / "call-s1.md"
    header = launch.checkpoint.read_checkpoint(root, "call-s1", launch.checkpoint._texts())[1].header
    assert header.parent == "_aitna/.ergon/C5-alpha/sessions/head.md"
    assert (header.session, header.harness, header.unit) == ("call-s1", "fake", "C5.1")
    assert header.report == ".fake/launch/call-s1.md"
    assert (header.model, header.state) == ("pi-test-1", "done")
    assert result.row.model == "pi-test-1"
    assert not (site.report_dir / "call-s1.raw.md").exists()

    broken = _block(REPORT.replace("## Commit\nabc1234\n\n", ""), CHECKPOINT.replace("## Next\n\nhand back\n\n", ""))
    answer.write_text(broken, encoding="utf-8")
    with pytest.raises(launch.StageBlockError) as caught:
        launch.call(_stage_request("call-s2"), registry, {}, site)
    problems = " ".join(caught.value.problems)
    assert "section Commit is missing" in problems
    assert "no section 'Next'" in problems
    assert caught.value.raw == site.report_dir / "call-s2.raw.md"
    assert caught.value.raw.read_text(encoding="utf-8") == broken.rstrip("\n") + "\n"
    assert not (site.report_dir / "call-s2.md").exists()
    assert not launch.checkpoint.session_files(root, "call-s2")
    unlabelled = [row for row in launch.read_evaluations(site.evaluations) if row.call_id == "call-s2"]
    assert [row.model for row in unlabelled] == ["unknown"]

    answer.write_text("no block at all\n", encoding="utf-8")
    with pytest.raises(launch.StageBlockError, match="carries no stage block"):
        launch.call(_stage_request("call-s3"), registry, {}, site)
    answer.write_text(_block().rsplit("=== AKMON STAGE BLOCK END", 1)[0], encoding="utf-8")
    with pytest.raises(launch.StageBlockError, match="never closed"):
        launch.call(_stage_request("call-s4"), registry, {}, site)


def test_a_carrier_is_allowed_the_common_table_and_its_own_row_matched_case_sensitively():
    env = {
        "PATH": "/bin",
        "path": "lower",
        "https_proxy": "p",
        "LC_ALL": "C",
        "AKMON_X": "1",
        "OPENAI_API_KEY": "o",
        "ANTHROPIC_API_KEY": "a",
        "AWS_PROFILE": "dev",
        "FOREIGN": "no",
    }
    common = {"PATH": "/bin", "https_proxy": "p", "LC_ALL": "C", "AKMON_X": "1"}

    assert launch.allowed_environment(env, REGISTRY, "codex", None) == {**common, "OPENAI_API_KEY": "o"}
    claude = launch.allowed_environment(env, REGISTRY, "claude", None)
    assert claude == {**common, "ANTHROPIC_API_KEY": "a", "AWS_PROFILE": "dev"}


def test_an_overlay_adds_names_and_prefixes_and_a_declared_row_gets_the_common_table(tmp_path: Path):
    root = _project(tmp_path)
    overlay = routing.overlay_path(root)
    overlay.parent.mkdir(parents=True, exist_ok=True)
    overlay.write_text(
        json.dumps(
            {
                "opinion_env": {"names": {"TEAM_PROXY": True, "TERM": False}},
                "providers": {
                    "codex": {"env_names": {"AZURE_OPENAI_API_KEY": True}, "env_prefixes": {"CORP_": True}},
                    "mine": {"argv": ["mine"], "family": "qwen"},
                },
            }
        ),
        encoding="utf-8",
    )
    registry = routing.load_registry(_AKMON, root)
    env = {"TEAM_PROXY": "t", "TERM": "x", "AZURE_OPENAI_API_KEY": "z", "CORP_A": "c", "OPENAI_API_KEY": "o"}

    codex = launch.allowed_environment(env, registry, "codex", root)
    assert codex == {"TEAM_PROXY": "t", "AZURE_OPENAI_API_KEY": "z", "CORP_A": "c", "OPENAI_API_KEY": "o"}
    assert launch.allowed_environment(env, registry, "mine", root) == {"TEAM_PROXY": "t"}
