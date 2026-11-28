"""``common/session_digest.py`` and ``akmon learn digest``: the cost counts of recorded sessions (A91.2, spec R1).

The fixtures are small synthetic transcripts under ``fixtures/session_digest/``; the JavaScript twin pins the
same literals in ``js/common/session_digest.test.mjs`` and ``js/akmon/_learn.test.mjs``.
"""

from __future__ import annotations

import io
import json
import os
import shutil
from datetime import UTC, datetime
from pathlib import Path

from akmon import _learn
from common import session_digest, transcripts

FIXTURES = Path(__file__).parent / "fixtures" / "session_digest"
NOW = datetime(2026, 10, 28, 9, 30, 0, tzinfo=UTC)
RULES = session_digest.read_rules()


def _subagent_lines(agent_id: str) -> list[str]:
    path = FIXTURES / "claude" / "claudeone" / "subagents" / f"agent-{agent_id}.jsonl"
    return path.read_text(encoding="utf-8").splitlines() if path.is_file() else []


def _claude() -> session_digest.SessionDigest:
    lines = (FIXTURES / "claude" / "claudeone.jsonl").read_text(encoding="utf-8").splitlines()
    return session_digest.digest_claude_lines(lines, RULES, _subagent_lines, "claudeone")


def _codex() -> session_digest.SessionDigest:
    lines = (FIXTURES / "codex" / "rollout-codexone.jsonl").read_text(encoding="utf-8").splitlines()
    return session_digest.digest_codex_lines(lines, RULES, "codexone")


def test_counts():
    digest = _claude()
    assert (digest.kind, digest.version) == ("claude", "2.1.332")
    assert (digest.compactions, digest.interrupts) == (2, 2)
    # two timed runs: 12.5 s (uv run pytest) and 3.0 s (node --test after a cd); grep and echo are not runs
    assert (digest.test_runs, digest.test_timed, digest.test_wall_ms, digest.test_longest_ms) == (2, 2, 15500, 12500)
    # `git stash list` and a quoted `git stash` are not stash commands;
    # checkout --, revert, reset --hard and restore are reverts
    assert (digest.stash_commands, digest.revert_commands) == (1, 4)

    by_agent = {call.subagent: call for call in digest.delegates}
    assert list(by_agent) == ["k_implementer", "k_explorer", "other"]
    implementer = by_agent["k_implementer"]
    assert (implementer.model, implementer.finished, implementer.duration_ms, implementer.tokens) == (
        "claude-sonnet-5-5",
        True,
        120000,
        50000,
    )
    # the first assistant message's input + cache creation tokens; one Monitor and one `sleep` wait;
    # a message split into blocks counts once
    assert (implementer.start_context, implementer.nested_waits, implementer.priced) == (40003, 2, True)
    assert round(implementer.cost_usd, 6) == 0.111766
    explorer = by_agent["k_explorer"]
    assert (explorer.model, explorer.finished, explorer.tokens, explorer.priced) == (
        "claude-haiku-5-5",
        True,
        3000,
        False,
    )
    unfinished = by_agent["other"]
    assert (unfinished.model, unfinished.finished, unfinished.duration_ms, unfinished.priced) == (
        "mystery-1",
        False,
        0,
        False,
    )


def test_counts_in_a_codex_rollout():
    digest = _codex()
    assert (digest.kind, digest.version) == ("codex", "0.200.0")
    assert (digest.compactions, digest.interrupts) == (1, 1)
    assert (digest.test_runs, digest.test_timed, digest.stash_commands, digest.revert_commands) == (1, 0, 1, 1)
    assert [(call.subagent, call.finished) for call in digest.delegates] == [("p_explorer", False)]


def test_owner_messages():
    claude, codex = _claude(), _codex()
    # the typed prompt, the relay, the status ask and the plain go-ahead;
    # reminders, notifications, meta and sidechain records are not the owner's
    assert (claude.owner_messages, claude.relayed, claude.status_asks) == (4, 1, 1)
    # the injected AGENTS.md message is not the owner's
    assert (codex.owner_messages, codex.relayed, codex.status_asks) == (2, 0, 1)
    # a status marker in a long message is not a status ask
    long_status = json.dumps({"type": "user", "message": {"content": "статус " + "x" * RULES.owner.status_max_chars}})
    long_digest = session_digest.digest_claude_lines([long_status], RULES, _subagent_lines)
    assert (long_digest.owner_messages, long_digest.relayed, long_digest.status_asks) == (1, 0, 0)
    rows = session_digest.measurement_rows(
        [claude, codex], RULES, session_digest.Reproduction("c", "r", None), "2026-10-28"
    )
    owner_row = next(row for row in rows if "owner messages" in row)
    assert "relaying a prompt 1 and asking for status 2" in owner_row
    assert "heuristic" in owner_row


class _Project:
    """A project with the Claude and Codex fixtures laid out where ``akmon learn`` looks for them."""

    def __init__(self, tmp_path: Path) -> None:
        self.root = tmp_path / "proj"
        (self.root / "_aitna").mkdir(parents=True)
        (self.root / "AGENTS.md").write_text("# AGENTS\n", encoding="utf-8")
        (self.root / "_aitna" / ".akmon.toml").write_text('mount = "package"\n', encoding="utf-8")
        self.claude, self.codex = tmp_path / "claude", tmp_path / "codex"
        directory = transcripts.transcripts_dir(self.root, self.claude)
        shutil.copytree(FIXTURES / "claude", directory)
        rollouts = self.codex / "sessions" / "2026" / "10" / "27"
        rollouts.mkdir(parents=True)
        rollout = FIXTURES / "codex" / "rollout-codexone.jsonl"
        text = rollout.read_text(encoding="utf-8").replace("/work/project", str(self.root))
        (rollouts / rollout.name).write_text(text, encoding="utf-8")
        stamp = datetime(2026, 10, 27, 12, 0, tzinfo=UTC).timestamp()
        for path in [*directory.glob("*.jsonl"), rollouts / rollout.name]:
            os.utime(path, (stamp, stamp))

    def digest(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        environ = {"CLAUDE_CONFIG_DIR": str(self.claude), "CODEX_HOME": str(self.codex)}
        code = _learn.main(["digest", *argv], _learn.LearnIO(environ, self.root, out, err, lambda: NOW))
        return code, out.getvalue(), err.getvalue()


def test_row_reproducible(tmp_path):
    project = _Project(tmp_path)
    code, first, err = project.digest("--all")
    assert (code, err) == (0, "")
    assert project.digest("--all")[1] == first

    header, *rows = first.splitlines()
    assert header.startswith("akmon learn: digest of 2 sessions, taken at 2026-10-28T09:30:00Z")
    assert len(rows) == 6
    claude_root = transcripts.transcripts_dir(project.root, project.claude).as_posix()
    for row in rows:
        assert row.startswith("- M<n> · session digest: ")
        assert "reproduce with `akmon learn digest --all` over " in row
        assert (
            f"project={project.root.as_posix()} claude={claude_root} codex={(project.codex / 'sessions').as_posix()}"
            in row
        )
        assert "· 2026-10-28 · replay (2 sessions, all recorded) ·" in row
        assert "Claude Code 2.1.332, codex-cli 0.200.0" in row
    by_metric = {row.split(" · ")[1].split(" = ")[0]: row for row in rows}
    assert "compactions = 3 in 2 sessions, 2 sessions with at least one" in by_metric["session digest: compactions"]
    assert "test runs = 3, 2 timed, wall time 15.5 s in total, longest 12.5 s" in by_metric["session digest: test runs"]
    assert "git stash commands = 2, revert commands" in by_metric["session digest: git stash commands"]
    delegates = by_metric["session digest: delegate calls"]
    assert (
        "delegate calls = 4, 2 finished; models - x1, claude-haiku-5-5 x1, claude-sonnet-5-5 x1, mystery-1 x1"
        in delegates
    )
    assert "tokens 53000; cost 0.11 USD at the tier's price (3 calls unpriced" in delegates
    assert "starting context median 40003 tokens (min 40003, max 40003) over 1 calls" in delegates


def test_digest_since_the_last_run_names_its_bound_and_command_flags(tmp_path):
    project = _Project(tmp_path)
    state = project.root / "_aitna" / ".local" / "learning.json"
    state.parent.mkdir(parents=True)
    state.write_text(json.dumps({"last_run": "2026-10-01T00:00:00Z", "since": None, "sessions": []}), encoding="utf-8")
    code, out, _ = project.digest("--project-root", str(project.root))
    assert code == 0
    row = out.splitlines()[1]
    assert "replay (2 sessions modified after 2026-10-01T00:00:00Z)" in row
    assert f"reproduce with `akmon learn digest --project-root {project.root}` over " in row


def test_digest_with_no_sessions_says_so_and_prints_no_rows(tmp_path):
    project = _Project(tmp_path)
    code, out, _ = project.digest("--all")
    assert code == 0 and out
    shutil.rmtree(project.claude)
    shutil.rmtree(project.codex)
    assert project.digest("--all")[1] == "akmon learn: no sessions of this project found\n"


def test_digest_refuses_a_flag_it_does_not_take(tmp_path):
    code, out, err = _Project(tmp_path).digest("--at", "x")
    assert code == 2 and out == ""
    assert err.startswith("akmon learn: digest takes only --all; got '--at'\nusage: ")


def _priced_costs() -> list[float]:
    """The cost of each delegate of ``fixtures/session_digest/pricing``, in launch order, rounded to 1e-8 USD."""
    base = FIXTURES / "pricing"
    lines = (base / "pricing.jsonl").read_text(encoding="utf-8").splitlines()

    def subagent_lines(agent_id: str) -> list[str]:
        return (base / "subagents" / f"agent-{agent_id}.jsonl").read_text(encoding="utf-8").splitlines()

    digest = session_digest.digest_claude_lines(lines, RULES, subagent_lines, "pricing")
    assert all(call.priced for call in digest.delegates)
    return [round(call.cost_usd, 8) for call in digest.delegates]


def test_the_price_table_follows_the_vendors_list():
    costs = dict(
        zip(
            ["split", "fable51", "opus4", "opus41", "opus45", "haiku_long", "haiku_edge", "no_split"],
            _priced_costs(),
            strict=True,
        )
    )
    # 10 in, 20 out, 1000 read, 2000 five-minute and 3000 one-hour write on Sonnet 5.5 (2 / 10 / 0.10 / 2.50 / 4)
    assert costs["split"] == 0.01732
    # 1000 in, 100 out and a million cache-read tokens on Fable 5.1: the read is 0.25, not 1.0
    assert costs["fable51"] == 0.265
    # the same usage (100 in, 100 out, 1000 one-hour write): Opus 4 and 4.1 at 15 / 75, Opus 4.5 stays at 5 / 25
    assert (costs["opus4"], costs["opus41"], costs["opus45"]) == (0.039, 0.039, 0.013)
    # a Haiku 5.5 request of 131000 prompt tokens is in the long tier; one of exactly 100000 is not
    assert costs["haiku_long"] == 0.01525
    assert costs["haiku_edge"] == 0.00349
    # a usage without the cache_creation split prices cache_creation_input_tokens at the 5-minute rate
    assert costs["no_split"] == 0.0025
