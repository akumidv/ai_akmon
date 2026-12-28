/**
 * node:test for `js/tools/model_routing/launch.mjs` — the launch layer (ADR 0034/D09), the twin of
 * `meta/tests/test_launch.py`. No test starts a real carrier: the runner tests start `/bin/sh`.
 */

import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

import { embeddedTreeRoot } from "../../akmon/_tree.mjs";
import { read } from "../../common/jsondata.mjs";
import { tempDir } from "../../common/temp_dir.test.mjs";
import { main as dispatchMain } from "./dispatch.mjs";
import {
  CallRequest,
  Completed,
  EVALUATIONS_FILE,
  LaunchStartError,
  Site,
  allowedEnvironment,
  appendEvaluation,
  call,
  checkWriteLaunch,
  evaluationRow,
  evaluationsPath,
  leaseContext,
  newCallId,
  readEvaluations,
  renderRow,
  run,
  substitutionNotice,
  substitutionReason,
} from "./launch.mjs";
import { LaunchModeError, LaunchTarget, WRITE_MODE, loadRegistry, localOverlayPath } from "./routing.mjs";
import { acquireLease, parkTexts } from "../park/park.mjs";
import { checkpointTexts, readCheckpoint } from "../park/checkpoint.mjs";
import { main as opinionMain } from "./second_opinion.mjs";

/**
 * Run a tool's `main` with the process streams captured.
 * @param {(argv: string[]) => number} main
 * @param {string[]} argv
 * @returns {{code: number, stdout: string, stderr: string}}
 */
function capture(main, argv) {
  let stdout = "";
  let stderr = "";
  const out = process.stdout.write;
  const err = process.stderr.write;
  process.stdout.write = /** @type {any} */ (
    (/** @type {string} */ text) =>
      ((stdout += text), true)
  );
  process.stderr.write = /** @type {any} */ (
    (/** @type {string} */ text) =>
      ((stderr += text), true)
  );
  try {
    return { code: main(argv), stdout, stderr };
  } finally {
    process.stdout.write = out;
    process.stderr.write = err;
  }
}

/**
 * A scratch project whose resolved aliases map the codex alias `sol` to a concrete id.
 * @returns {string} the project root
 */
function project() {
  const root = tempDir("launch-test-");
  fs.writeFileSync(path.join(root, "AGENTS.md"), "x\n");
  fs.writeFileSync(path.join(root, "pack.md"), "material\n");
  fs.mkdirSync(path.join(root, "_aitna", ".local"), { recursive: true });
  const stored = { codex: { source: "test", client: null, aliases: { sol: "gpt-6.1-sol" } } };
  fs.writeFileSync(path.join(root, "_aitna", ".local", "model-aliases.json"), JSON.stringify(stored));
  return root;
}

for (const target of [
  "claude:opus@max",
  "codex:sol@high",
  "codex:default@high",
  "pi:default@high",
  "qwen:default",
  "claude",
]) {
  test(`the dispatch and the second opinion build one argv for ${target}`, () => {
    const root = project();
    const chosen = capture(dispatchMain, [
      ...["--project-root", root, "select", "--operation", "review", "--mode", "explicit"],
      ...["--explicit", target, "--dry-run"],
    ]);
    assert.equal(chosen.code, 0);
    const dispatchArgv = chosen.stdout.trim().split("\n").at(-1) ?? "";
    const opinion = capture(opinionMain, [
      ...["--project-root", root, "--session-provider", "other", "--provider", target, "--dry-run"],
      ...["--gate", "code-verify", "--gate-pack", path.join(root, "pack.md")],
    ]);
    assert.equal(opinion.code, 0);
    const opinionArgv = opinion.stdout.split("\n")[0];
    if (target.startsWith("qwen")) {
      assert.equal(opinionArgv, dispatchArgv);
    } else {
      assert.ok(opinionArgv.startsWith(`${dispatchArgv} `));
    }
  });
}

test("run captures stdout, then stderr after a marker, and the exit status", () => {
  const completed = run(["/bin/sh", "-c", "echo out; echo err >&2; exit 3"], tempDir("launch-run-"), {});
  assert.deepEqual(completed, new Completed("out\n\n[stderr]\nerr", 3));
});

test("run feeds stdin text to the carrier", () => {
  const completed = run(["/bin/sh", "-c", "cat"], tempDir("launch-run-"), {}, "hi");
  assert.equal(completed.output, "hi");
});

test("run reports a command that cannot start", () => {
  assert.throws(() => run(["no-such-carrier-binary"], tempDir("launch-run-"), {}), LaunchStartError);
});

// --------------------------------------------------------------------------------------
// A85.2: the write fence (R2), the substitution notice (R6), the report and the stage block (R8),
// the evaluation row (R10) — the twin of the second half of `meta/tests/test_launch.py` and of
// `meta/tests/test_dispatch_evaluations.py`.
// --------------------------------------------------------------------------------------

const TREE = embeddedTreeRoot();
const AGENTS = /** @type {import("./routing.mjs").AgentsData} */ (
  read(path.join(TREE, "tools", "model_routing", "agents.json"))
);
const RUNTIME = /** @type {import("../../common/runtime.mjs").RuntimeData} */ (
  read(path.join(TREE, "common", "runtime.json"))
);
const ERGON = "C5-alpha";

/**
 * @param {string} cwd
 * @param {string[]} args
 */
function git(cwd, ...args) {
  const flags = ["-c", "user.email=t@example.com", "-c", "user.name=t", "-c", "commit.gpgsign=false"];
  const env = { ...process.env };
  for (const name of ["GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"]) {
    delete env[name];
  }
  execFileSync("git", [...flags, ...args], { cwd, stdio: "ignore", env });
}

/**
 * A git main checkout with the ergon `C5-alpha` holding athlos 1, one commit.
 * @returns {string}
 */
function mainCheckout() {
  const root = path.join(tempDir("launch-write-"), "project");
  fs.mkdirSync(path.join(root, "_aitna", ".ergon", ERGON, "1"), { recursive: true });
  fs.writeFileSync(path.join(root, "AGENTS.md"), "# agents\n");
  git(root, "init", "-q");
  git(root, "add", "AGENTS.md");
  git(root, "commit", "-q", "-m", "init");
  return root;
}

/**
 * @param {string} root
 * @param {boolean} [lease]
 * @returns {string}
 */
function jobWorktree(root, lease = true) {
  const worktree = path.join(root, ".worktrees", `${ERGON}.1`);
  git(root, "worktree", "add", "-q", worktree, "-b", `_aitna/${ERGON}.1`);
  if (lease) {
    const holder = { harness: "", sessionId: "", machine: leaseContext(0).machine, worktree };
    acquireLease(path.join(root, "_aitna", ".ergon", ERGON, "1"), holder, parkTexts(), leaseContext(Date.now() / 1000));
  }
  return worktree;
}

/**
 * Declare the carrier `fake` in the project's local overlay.
 * @param {string} root
 * @param {Record<string, unknown>} row
 */
function declareCarrier(root, row) {
  const overlay = localOverlayPath(AGENTS, root);
  fs.mkdirSync(path.dirname(overlay), { recursive: true });
  fs.writeFileSync(overlay, JSON.stringify({ providers: { fake: row } }));
}

/**
 * @param {string} root
 * @param {string} target
 * @param {string[]} extra
 * @returns {string[]}
 */
function writeSelect(root, target, ...extra) {
  return [
    ...["--project-root", root, "select", "--operation", "implement", "--mode", "explicit"],
    ...["--explicit", target, "--write", ...extra],
  ];
}

/**
 * @param {string} root
 * @param {Record<string, string>} [env]
 * @returns {Site}
 */
function site(root, env = {}) {
  return new Site({
    root,
    reportDir: path.join(root, ".fake", "launch"),
    evaluations: evaluationsPath(root),
    env,
    lease: leaseContext(Date.now() / 1000),
  });
}

/**
 * @param {string} callId
 * @param {Record<string, unknown>} [over]
 * @returns {CallRequest}
 */
function request(callId, over = {}) {
  return new CallRequest({
    callId,
    operation: "review",
    target: new LaunchTarget("fake", null, null),
    prompt: "look",
    role: "auditor",
    ...over,
  });
}

/**
 * @param {string} root
 * @returns {Json}
 */
function registryOf(root) {
  return loadRegistry(AGENTS, TREE, root);
}

/** @typedef {import("../../common/pyvalue.mjs").Json} Json */

test("test_write_launch_refused_outside_worktree", () => {
  const root = mainCheckout();
  declareCarrier(root, { argv: ["true"], write_fence: ["true"] });
  const refused = capture(dispatchMain, writeSelect(root, "fake"));
  assert.equal(refused.code, 2);
  assert.equal(refused.stdout, "");
  assert.match(refused.stderr, /only in a job worktree/u);
  assert.ok(refused.stderr.includes(".worktrees/<ergon>-<name>.<n>"));
  assert.throws(
    () => checkWriteLaunch(AGENTS, registryOf(root), "fake", root, leaseContext(Date.now() / 1000)),
    LaunchModeError,
  );
});

test("test_headless_write_still_needs_a_worktree", () => {
  const root = mainCheckout();
  const holder = { harness: "claude", sessionId: "s1", machine: leaseContext(0).machine, worktree: root };
  acquireLease(path.join(root, "_aitna", ".ergon", ERGON, "1"), holder, parkTexts(), leaseContext(Date.now() / 1000));
  declareCarrier(root, { argv: ["true"], write_fence: ["true"] });
  assert.throws(
    () =>
      call(
        AGENTS,
        RUNTIME,
        registryOf(root),
        {},
        {
          request: new CallRequest({
            callId: "call-0123456789",
            operation: "implement",
            target: new LaunchTarget("fake", null, null),
            prompt: "do it",
            mode: WRITE_MODE,
          }),
          site: site(root),
        },
      ),
    LaunchModeError,
  );
});

test("test_write_launch_needs_the_lease_of_its_athlos", () => {
  const root = mainCheckout();
  const worktree = jobWorktree(root, false);
  declareCarrier(worktree, { argv: ["true"], write_fence: ["true"] });
  const refused = capture(dispatchMain, writeSelect(worktree, "fake"));
  assert.equal(refused.code, 2);
  assert.ok(refused.stderr.includes("no live lease of it names this worktree (no lease)"));
});

test("test_write_launch_runs_in_its_job_worktree", () => {
  const root = mainCheckout();
  const worktree = jobWorktree(root);
  declareCarrier(worktree, { argv: ["sh", "-c", "echo read"], write_fence: ["sh", "-c", "echo write"] });
  const chosen = capture(dispatchMain, writeSelect(worktree, "fake", "--dry-run"));
  assert.equal(chosen.code, 0);
  assert.equal(chosen.stdout.trim().split("\n").at(-1), "sh -c echo write");
  const found = checkWriteLaunch(AGENTS, registryOf(worktree), "fake", worktree, leaseContext(Date.now() / 1000));
  assert.deepEqual([found.ergonId, found.number, found.unit], ["C5", 1, "C5.1"]);
});

test("test_unfenced_carrier_read_only", () => {
  const root = mainCheckout();
  const worktree = jobWorktree(root);
  for (const place of [root, worktree]) {
    const refused = capture(dispatchMain, writeSelect(place, "codex:sol"));
    assert.equal(refused.code, 2);
    assert.ok(refused.stderr.includes("provider 'codex' declares no write fence, so it is offered read-only"));
    assert.ok(refused.stderr.includes("cannot be fenced to a worktree"));
  }
  for (const fence of ["not a list", [], ["true", ""]]) {
    declareCarrier(worktree, { argv: ["true"], write_fence: fence });
    const bad = capture(dispatchMain, writeSelect(worktree, "fake"));
    assert.equal(bad.code, 2);
    assert.ok(bad.stderr.includes("write_fence that is not a non-empty list of non-empty strings"));
  }
});

test("a write call carries the actor and runs in the worktree", () => {
  const root = mainCheckout();
  const worktree = jobWorktree(root);
  const script = 'printf "%s|%s|%s" "$AKMON_ACTOR" "${AKMON_RUN_BRANCH:-none}" "$(pwd -P)"';
  declareCarrier(worktree, { argv: ["true"], write_fence: ["sh", "-c", script, "fake"] });
  const write = request("call-w1", { mode: WRITE_MODE, operation: "implement", role: "engineer", prompt: "do it" });
  const here = new Site({
    ...site(worktree, { AKMON_ACTOR: "developer", AKMON_RUN_BRANCH: "stale" }),
    actor: "autonomous",
    runBranch: "agent/C5-x",
  });
  const result = call(AGENTS, RUNTIME, registryOf(worktree), {}, { request: write, site: here });
  assert.equal(fs.readFileSync(result.report, "utf8"), `autonomous|agent/C5-x|${fs.realpathSync(worktree)}\n`);
  declareCarrier(root, { argv: ["true"], write_fence: ["true"] });
  assert.throws(
    () =>
      call(
        AGENTS,
        RUNTIME,
        registryOf(root),
        {},
        { request: request("call-w2", { mode: WRITE_MODE }), site: site(root) },
      ),
    LaunchModeError,
  );
});

test("test_substitution_notice", () => {
  assert.equal(substitutionNotice(AGENTS, "claude", "claude", "sonnet", "dispatch x was named"), null);
  assert.equal(substitutionNotice(AGENTS, null, "codex", "sol", "reason"), null);
  assert.equal(
    substitutionNotice(AGENTS, "claude", "codex", "sol", "dispatch review-codex-auditor was named"),
    "launch: codex (model sol) serves in place of the session's own claude: dispatch review-codex-auditor was named",
  );
  assert.match(substitutionNotice(AGENTS, "claude", "codex", null, "r") ?? "", /model unknown/u);
  assert.equal(substitutionReason(AGENTS, "explicit", "-", "codex:sol@high"), "codex:sol@high was named explicitly");
});

test("the dispatch discloses a substitution on stderr and only then", () => {
  const root = project();
  const base = ["--project-root", root, "select", "--operation", "review"];
  const other = capture(dispatchMain, [
    ...base,
    "--mode",
    "explicit",
    "--explicit",
    "codex:sol",
    "--session-provider",
    "claude",
  ]);
  assert.equal(other.code, 0);
  assert.equal(
    other.stderr,
    "launch: codex (model sol) serves in place of the session's own claude: codex:sol was named explicitly\n",
  );
  assert.equal(other.stdout, "explicit:codex:sol codex:sol\n");
  const own = capture(dispatchMain, [
    ...base,
    "--mode",
    "explicit",
    "--explicit",
    "claude:opus",
    "--session-provider",
    "claude",
  ]);
  assert.equal(own.stderr, "");
  const off = capture(dispatchMain, [...base, "--mode", "off", "--session-provider", "claude"]);
  assert.equal(off.stderr, "");
  const named = capture(dispatchMain, [
    ...base,
    "--mode",
    "named",
    "--id",
    "review-codex-auditor",
    "--session-provider",
    "claude",
  ]);
  assert.ok(named.stderr.endsWith("dispatch review-codex-auditor was named\n"));
});

/**
 * @param {string} root
 * @param {string} answer the file the fake carrier prints
 * @param {Record<string, unknown>} [more]
 * @returns {Json}
 */
function fakeRegistry(root, answer, more = {}) {
  declareCarrier(root, { argv: ["sh", "-c", 'cat "$0"', answer], ...more });
  return registryOf(root);
}

test("test_report_written_and_named", () => {
  const root = path.join(tempDir("launch-report-"), "project");
  fs.mkdirSync(root, { recursive: true });
  const answer = path.join(path.dirname(root), "answer.txt");
  fs.writeFileSync(answer, "the review says: fine\n");
  const registry = fakeRegistry(root, answer);
  const here = site(root);
  const result = call(AGENTS, RUNTIME, registry, {}, { request: request("call-r1"), site: here });
  assert.equal(result.report, path.join(root, ".fake", "launch", "call-r1.md"));
  assert.equal(fs.readFileSync(result.report, "utf8"), "the review says: fine\n");
  assert.equal(result.returncode, 0);
  assert.equal(result.checkpoint, null);
  assert.deepEqual(
    readEvaluations(here.evaluations).map((row) => row.callId),
    ["call-r1"],
  );
  assert.throws(() => call(AGENTS, RUNTIME, registry, {}, { request: request("call-r1"), site: here }), /call-r1/u);
  assert.equal(readEvaluations(here.evaluations).length, 1);
  assert.notEqual(newCallId(), newCallId());
});

const REPORT = `## Files changed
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
`;

const CHECKPOINT = `---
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
`;

/**
 * @param {string} [report]
 * @param {string} [checkpoint]
 * @returns {string}
 */
function block(report = REPORT, checkpoint = CHECKPOINT) {
  const fences = AGENTS.launch.block;
  const parts = [
    fences.begin,
    report.replace(/\n+$/u, ""),
    fences.checkpoint,
    checkpoint.replace(/\n+$/u, ""),
    fences.end,
  ];
  return `I looked at it.\n${parts.join("\n")}\n`;
}

/**
 * @param {string} callId
 * @returns {CallRequest}
 */
function stage(callId) {
  return new CallRequest({
    callId,
    operation: "review",
    target: new LaunchTarget("fake", null, "high"),
    prompt: "stage brief",
    role: "auditor",
    expectsBlock: true,
    unit: "C5.1",
    parent: "_aitna/.ergon/C5-alpha/sessions/head.md",
  });
}

test("test_read_only_block_written", () => {
  const root = mainCheckout();
  const answer = path.join(path.dirname(root), "answer.txt");
  fs.writeFileSync(answer, block());
  const registry = fakeRegistry(root, answer, { efforts: { flag: "--effort {effort}", levels: ["high"] } });
  const here = site(root);
  const result = call(AGENTS, RUNTIME, registry, {}, { request: stage("call-s1"), site: here });
  assert.equal(fs.readFileSync(result.report, "utf8"), REPORT);
  assert.equal(
    result.checkpoint,
    path.join(fs.realpathSync(root), "_aitna", ".ergon", ERGON, "sessions", "call-s1.md"),
  );
  const { header } = readCheckpoint(root, "call-s1", checkpointTexts())[1];
  assert.equal(header.parent, "_aitna/.ergon/C5-alpha/sessions/head.md");
  assert.deepEqual([header.session, header.harness, header.unit], ["call-s1", "fake", "C5.1"]);
  assert.equal(header.report, ".fake/launch/call-s1.md");
  assert.deepEqual([header.model, header.state], ["pi-test-1", "done"]);
  assert.equal(result.row.model, "pi-test-1");
  assert.equal(fs.existsSync(path.join(here.reportDir, "call-s1.raw.md")), false);

  const broken = block(
    REPORT.replace("## Commit\nabc1234\n\n", ""),
    CHECKPOINT.replace("## Next\n\nhand back\n\n", ""),
  );
  fs.writeFileSync(answer, broken);
  let failure = /** @type {import("./launch.mjs").StageBlockError | null} */ (null);
  try {
    call(AGENTS, RUNTIME, registry, {}, { request: stage("call-s2"), site: here });
  } catch (exc) {
    failure = /** @type {import("./launch.mjs").StageBlockError} */ (exc);
  }
  const problems = (failure?.problems ?? []).join(" ");
  assert.match(problems, /section Commit is missing/u);
  assert.match(problems, /no section 'Next'/u);
  assert.equal(failure?.raw, path.join(here.reportDir, "call-s2.raw.md"));
  assert.equal(fs.readFileSync(failure?.raw ?? "", "utf8"), `${broken.replace(/\n+$/u, "")}\n`);
  assert.equal(fs.existsSync(path.join(here.reportDir, "call-s2.md")), false);
  const models = readEvaluations(here.evaluations)
    .filter((row) => row.callId === "call-s2")
    .map((row) => row.model);
  assert.deepEqual(models, ["unknown"]);

  fs.writeFileSync(answer, "no block at all\n");
  assert.throws(
    () => call(AGENTS, RUNTIME, registry, {}, { request: stage("call-s3"), site: here }),
    /carries no stage block/u,
  );
  fs.writeFileSync(answer, block().split("=== AKMON STAGE BLOCK END")[0]);
  assert.throws(() => call(AGENTS, RUNTIME, registry, {}, { request: stage("call-s4"), site: here }), /never closed/u);
});

/**
 * @param {string} callId
 * @param {string | null} [served]
 * @returns {import("./launch.mjs").EvaluationRow}
 */
function row(callId, served = "sol") {
  const asked = new CallRequest({
    callId,
    operation: "review",
    target: new LaunchTarget("codex", "sol", "high"),
    prompt: "héllo",
    role: "auditor",
  });
  return evaluationRow(AGENTS, asked, served, 120);
}

test("test_append_only", () => {
  const file = path.join(tempDir("launch-rows-"), ".local", EVALUATIONS_FILE);
  appendEvaluation(row("call-a"), file);
  const first = fs.readFileSync(file);
  appendEvaluation(row("call-b"), file);
  appendEvaluation(row("call-c", null), file);
  const after = fs.readFileSync(file);
  assert.ok(after.subarray(0, first.length).equals(first));
  assert.deepEqual(
    readEvaluations(file).map((found) => found.callId),
    ["call-a", "call-b", "call-c"],
  );
  assert.equal(
    first.toString("utf8"),
    '{"call_id":"call-a","operation":"review","role":"auditor","target_kind":"headless","carrier":"codex",' +
      '"model":"sol","effort":"high","tokens":null,"context_bytes":6,"wall_ms":120}\n',
  );
});

test("an unconfirmed model reads unknown", () => {
  assert.equal(row("call-a", null).model, "unknown");
  assert.equal(row("call-b", "").model, "unknown");
  assert.equal(row("call-c", "gpt-6.1-sol").model, "gpt-6.1-sol");
});

test("a torn tail is ignored and not continued", () => {
  const file = path.join(tempDir("launch-rows-"), EVALUATIONS_FILE);
  appendEvaluation(row("call-a"), file);
  appendEvaluation(row("call-b"), file);
  const whole = fs.readFileSync(file);
  const line = renderRow(row("call-c"));
  fs.appendFileSync(file, line.slice(0, Math.floor(line.length / 2)));
  assert.deepEqual(
    readEvaluations(file).map((found) => found.callId),
    ["call-a", "call-b"],
  );
  appendEvaluation(row("call-d"), file);
  assert.deepEqual(
    readEvaluations(file).map((found) => found.callId),
    ["call-a", "call-b", "call-d"],
  );
  assert.ok(fs.readFileSync(file).subarray(0, whole.length).equals(whole));
  assert.deepEqual(readEvaluations(path.join(path.dirname(file), "missing.jsonl")), []);
});

test("a whole row that is not a call row is refused, an outcome row skipped", () => {
  const file = path.join(tempDir("launch-rows-"), EVALUATIONS_FILE);
  appendEvaluation(row("call-a"), file);
  fs.appendFileSync(file, '{"call_id":"call-a","outcome":"passed","label_source":"gate"}\n');
  assert.equal(readEvaluations(file).length, 1);
  fs.appendFileSync(file, '{"call_id":"call-b"}\n');
  assert.throws(() => readEvaluations(file), /line 3 is not an evaluation row/u);
});

test("no row field is a time", () => {
  const file = path.join(tempDir("launch-rows-"), EVALUATIONS_FILE);
  appendEvaluation(row("call-a"), file);
  const text = fs.readFileSync(file, "utf8");
  const names = Object.keys(JSON.parse(text));
  assert.deepEqual(
    names.filter((name) =>
      /^(time|timestamp|date|at|created|updated|written|started|finished|ts)$|_(at|date|time|timestamp)$/u.test(name),
    ),
    [],
  );
  assert.doesNotMatch(text, /\d{4}-\d{2}-\d{2}|\d{10,}/u);
});

test("allowedEnvironment: the common table and the carrier's own row, matched case-sensitively", () => {
  const registry = registryOf(project());
  const env = {
    PATH: "/bin",
    path: "lower",
    https_proxy: "p",
    LC_ALL: "C",
    AKMON_X: "1",
    OPENAI_API_KEY: "o",
    ANTHROPIC_API_KEY: "a",
    AWS_PROFILE: "dev",
    FOREIGN: "no",
  };
  const common = { PATH: "/bin", https_proxy: "p", LC_ALL: "C", AKMON_X: "1" };

  assert.deepEqual(allowedEnvironment(AGENTS, env, registry, "codex", null), { ...common, OPENAI_API_KEY: "o" });
  assert.deepEqual(allowedEnvironment(AGENTS, env, registry, "claude", null), {
    ...common,
    ANTHROPIC_API_KEY: "a",
    AWS_PROFILE: "dev",
  });
});

test("allowedEnvironment: an overlay adds names and prefixes; a declared row gets the common table", () => {
  const root = project();
  const file = path.join(root, "_aitna", "model-routing.json");
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(
    file,
    JSON.stringify({
      opinion_env: { names: { TEAM_PROXY: true, TERM: false } },
      providers: {
        codex: { env_names: { AZURE_OPENAI_API_KEY: true }, env_prefixes: { CORP_: true } },
        mine: { argv: ["mine"], family: "qwen" },
      },
    }),
  );
  const registry = registryOf(root);
  const env = { TEAM_PROXY: "t", TERM: "x", AZURE_OPENAI_API_KEY: "z", CORP_A: "c", OPENAI_API_KEY: "o" };

  assert.deepEqual(allowedEnvironment(AGENTS, env, registry, "codex", root), {
    TEAM_PROXY: "t",
    AZURE_OPENAI_API_KEY: "z",
    CORP_A: "c",
    OPENAI_API_KEY: "o",
  });
  assert.deepEqual(allowedEnvironment(AGENTS, env, registry, "mine", root), { TEAM_PROXY: "t" });
});
