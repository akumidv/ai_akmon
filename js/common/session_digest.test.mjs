/**
 * node:test for `js/common/session_digest.mjs` — the twin of `meta/tests/test_session_digest.py`
 * (A91.2). The fixtures are the Python's (`meta/tests/fixtures/session_digest/`) and the literals
 * are its, so a drift in either twin shows as a failing literal.
 */

import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

import { digestClaudeLines, digestCodexLines, measurementRows, readRules, splitLines } from "./session_digest.mjs";

const FIXTURES = fileURLToPath(new URL("../../meta/tests/fixtures/session_digest/", import.meta.url));
const RULES = readRules();

/**
 * One subagent transcript's lines, `[]` when the fixture has none.
 * @param {string} agentId
 * @returns {string[]}
 */
function subagentLines(agentId) {
  const file = join(FIXTURES, "claude", "claudeone", "subagents", `agent-${agentId}.jsonl`);
  return fs.existsSync(file) ? splitLines(fs.readFileSync(file, "utf8")) : [];
}

function claude() {
  const lines = splitLines(fs.readFileSync(join(FIXTURES, "claude", "claudeone.jsonl"), "utf8"));
  return digestClaudeLines(lines, RULES, subagentLines, "claudeone");
}

function codex() {
  const lines = splitLines(fs.readFileSync(join(FIXTURES, "codex", "rollout-codexone.jsonl"), "utf8"));
  return digestCodexLines(lines, RULES, "codexone");
}

test("counts: compactions, interrupts, test runs with wall time, stash and revert commands, delegates", () => {
  const digest = claude();
  assert.deepEqual([digest.kind, digest.version], ["claude", "2.1.332"]);
  assert.deepEqual([digest.compactions, digest.interrupts], [2, 2]);
  assert.deepEqual([digest.testRuns, digest.testTimed, digest.testWallMs, digest.testLongestMs], [2, 2, 15500, 12500]);
  assert.deepEqual([digest.stashCommands, digest.revertCommands], [1, 4]);

  const byAgent = Object.fromEntries(digest.delegates.map((call) => [call.subagent, call]));
  assert.deepEqual(Object.keys(byAgent), ["k_implementer", "k_explorer", "other"]);
  const implementer = byAgent.k_implementer;
  assert.deepEqual(
    [implementer.model, implementer.finished, implementer.durationMs, implementer.tokens],
    ["claude-sonnet-5-5", true, 120000, 50000],
  );
  assert.deepEqual([implementer.startContext, implementer.nestedWaits, implementer.priced], [40003, 2, true]);
  assert.equal(Math.round(implementer.costUsd * 1e6) / 1e6, 0.111766);
  const explorer = byAgent.k_explorer;
  assert.deepEqual(
    [explorer.model, explorer.finished, explorer.tokens, explorer.priced],
    ["claude-haiku-5-5", true, 3000, false],
  );
  const unfinished = byAgent.other;
  assert.deepEqual(
    [unfinished.model, unfinished.finished, unfinished.durationMs, unfinished.priced],
    ["mystery-1", false, 0, false],
  );
});

test("counts in a codex rollout", () => {
  const digest = codex();
  assert.deepEqual([digest.kind, digest.version], ["codex", "0.200.0"]);
  assert.deepEqual([digest.compactions, digest.interrupts], [1, 1]);
  assert.deepEqual([digest.testRuns, digest.testTimed, digest.stashCommands, digest.revertCommands], [1, 0, 1, 1]);
  assert.deepEqual(
    digest.delegates.map((call) => [call.subagent, call.finished]),
    [["p_explorer", false]],
  );
});

test("owner messages: relays and status asks are counted and marked heuristic", () => {
  const first = claude();
  const second = codex();
  assert.deepEqual([first.ownerMessages, first.relayed, first.statusAsks], [4, 1, 1]);
  assert.deepEqual([second.ownerMessages, second.relayed, second.statusAsks], [2, 0, 1]);
  const long = JSON.stringify({
    type: "user",
    message: { content: `статус ${"x".repeat(RULES.owner.statusMaxChars)}` },
  });
  const longDigest = digestClaudeLines([long], RULES, subagentLines);
  assert.deepEqual([longDigest.ownerMessages, longDigest.relayed, longDigest.statusAsks], [1, 0, 0]);
  const rows = measurementRows([first, second], RULES, { command: "c", roots: "r", since: null }, "2026-10-28");
  const ownerRow = rows.find((row) => row.includes("owner messages"));
  assert.ok(ownerRow?.includes("relaying a prompt 1 and asking for status 2"));
  assert.ok(ownerRow?.includes("heuristic"));
});

test("rows carry the command, the roots, the scope and the harness range", () => {
  const reproduction = { command: "akmon learn digest --all", roots: "project=/p claude=/c codex=/x", since: null };
  const rows = measurementRows([claude(), codex()], RULES, reproduction, "2026-10-28");
  assert.equal(rows.length, 6);
  for (const row of rows) {
    assert.ok(row.startsWith("- M<n> · session digest: "));
    assert.ok(row.includes("reproduce with `akmon learn digest --all` over project=/p claude=/c codex=/x"));
    assert.ok(
      row.includes("· Claude Code 2.1.332, codex-cli 0.200.0 · 2026-10-28 · replay (2 sessions, all recorded) ·"),
    );
  }
  const since = measurementRows([claude()], RULES, { ...reproduction, since: "2026-10-01T00:00:00Z" }, "2026-10-28");
  assert.ok(since[0].includes("replay (1 sessions modified after 2026-10-01T00:00:00Z)"));
  const delegates = rows[5];
  assert.ok(
    delegates.includes(
      "delegate calls = 4, 2 finished; models - x1, claude-haiku-5-5 x1, claude-sonnet-5-5 x1, mystery-1 x1",
    ),
  );
  assert.ok(delegates.includes("tokens 53000; cost 0.11 USD at the tier's price (3 calls unpriced"));
  assert.ok(delegates.includes("starting context median 40003 tokens (min 40003, max 40003) over 1 calls"));
  assert.ok(rows[3].includes("test runs = 3, 2 timed, wall time 15.5 s in total, longest 12.5 s"));
});

test("the price table follows the vendor's list: 5m/1h cache write, Fable 5.1 read, Opus 4/4.1, Haiku 5.5 long prompt", () => {
  const base = join(FIXTURES, "pricing");
  const lines = splitLines(fs.readFileSync(join(base, "pricing.jsonl"), "utf8"));
  const digest = digestClaudeLines(
    lines,
    RULES,
    (agentId) => splitLines(fs.readFileSync(join(base, "subagents", `agent-${agentId}.jsonl`), "utf8")),
    "pricing",
  );
  assert.ok(digest.delegates.every((call) => call.priced));
  const names = ["split", "fable51", "opus4", "opus41", "opus45", "haikuLong", "haikuEdge", "noSplit"];
  const costs = Object.fromEntries(
    digest.delegates.map((call, index) => [names[index], Math.round(call.costUsd * 1e8) / 1e8]),
  );
  // 10 in, 20 out, 1000 read, 2000 five-minute and 3000 one-hour write on Sonnet 5.5
  assert.equal(costs.split, 0.01732);
  // Fable 5.1: the cache read is 0.25, not 1.0
  assert.equal(costs.fable51, 0.265);
  // Opus 4 and 4.1 at 15 / 75, Opus 4.5 stays at 5 / 25
  assert.deepEqual([costs.opus4, costs.opus41, costs.opus45], [0.039, 0.039, 0.013]);
  // a Haiku 5.5 request of 131000 prompt tokens is in the long tier; one of exactly 100000 is not
  assert.equal(costs.haikuLong, 0.01525);
  assert.equal(costs.haikuEdge, 0.00349);
  // no cache_creation split: cache_creation_input_tokens at the 5-minute rate
  assert.equal(costs.noSplit, 0.0025);
});

test("splitLines is Python's splitlines", () => {
  assert.deepEqual(splitLines("a\nb\r\nc\u2028d\n"), ["a", "b", "c", "d"]);
  assert.deepEqual(splitLines(""), []);
});
