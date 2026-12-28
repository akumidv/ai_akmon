/**
 * node:test for `js/tools/model_routing/route.mjs`, the twin of `meta/tests/test_route.py`
 * (specification R7, R9, R11 to R15). The wrapper is a fake `hc` script on PATH and the clock is the
 * test's: no test starts a session.
 */

import { beforeEach, test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import { embeddedTreeRoot } from "../../akmon/_tree.mjs";
import { read } from "../../common/jsondata.mjs";
import { tempDir } from "../../common/temp_dir.test.mjs";
import { mungedProjectDir } from "../../common/transcripts.mjs";
import { sha256Hex } from "../../common/sha256.mjs";
import { acquireLease, parkTexts, readLease, releaseLease } from "../park/park.mjs";
import { Attempt, Result } from "./delivery.mjs";
import { CallRequest, CallResult, Site, evaluationsPath, leaseContext, readEvaluations } from "./launch.mjs";
import { launchTarget, loadRegistry } from "./routing.mjs";
import { main, routeHeadless, styleOf } from "./route.mjs";
import { BRIEF, Project, REPORT_BODY, terminal } from "./routekit.test.mjs";

const AKMON = embeddedTreeRoot();
const AGENTS = /** @type {any} */ (read(path.join(AKMON, "tools", "model_routing", "agents.json")));
const RUNTIME = /** @type {any} */ (read(path.join(AKMON, "common", "runtime.json")));

beforeEach(() => {
  for (const name of ["GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"]) {
    delete process.env[name];
  }
  process.env.GIT_CEILING_DIRECTORIES = os.tmpdir();
});

function project() {
  return new Project(tempDir("route-test-"));
}

/**
 * Run `main` for the project, capturing what it prints.
 * @param {Project} at
 * @param {string[]} argv
 * @param {{root?: string, adapters?: Record<string, import("./delivery.mjs").Adapter>}} [how]
 */
function run(at, argv, { root = at.root, adapters } = {}) {
  let out = "";
  let err = "";
  const { stdout, stderr } = process;
  const [writeOut, writeErr] = [stdout.write, stderr.write];
  stdout.write = /** @type {any} */ (
    (/** @type {string} */ text) =>
      ((out += text), true)
  );
  stderr.write = /** @type {any} */ (
    (/** @type {string} */ text) =>
      ((err += text), true)
  );
  try {
    const ports = { environ: at.env, cwd: at.root, clock: () => at.now, sleep: at.sleep, adapters };
    return { code: main(["--project-root", root, ...argv], ports), out, err };
  } finally {
    stdout.write = writeOut;
    stderr.write = writeErr;
  }
}

/**
 * @param {Project} at
 * @param {string[]} argv
 */
function json(at, argv) {
  const done = run(at, [...argv, "--json"]);
  return { ...done, document: JSON.parse(done.out) };
}

/**
 * @param {Project} at
 * @param {string} [name]
 * @param {string} [harness]
 * @param {string[]} [extra]
 */
function enroll(at, name = "bob", harness = "claude", extra = ["--terminal", "t1"]) {
  assert.equal(run(at, ["enroll", name, "--harness", harness, ...extra]).code, 0);
}

/**
 * @param {Project} at
 * @param {string[]} [extra]
 * @param {{peer?: string, brief?: string}} [to]
 */
function send(at, extra = [], { peer = "bob", brief = at.brief } = {}) {
  return run(at, ["send", brief, "--to", peer, ...extra]);
}

/** @param {Project} at */
function stateDir(at) {
  return path.join(at.root, "_aitna", ".local", "route");
}

/**
 * @param {Project} at
 * @returns {any[]}
 */
function records(at) {
  const folder = path.join(stateDir(at), "assignments");
  const names = fs.existsSync(folder) ? fs.readdirSync(folder).filter((name) => name.endsWith(".json")) : [];
  return names.sort().map((name) => JSON.parse(fs.readFileSync(path.join(folder, name), "utf8")));
}

/** @param {Project} at */
function record(at) {
  const found = records(at);
  assert.equal(found.length, 1);
  return found[0];
}

/** @param {Project} at */
function status(at) {
  return json(at, ["status", record(at).id]).document;
}

/**
 * @param {Project} at
 * @param {{ack?: string, body?: string, ready?: boolean, row?: any}} [report]
 * @returns {string}
 */
function writeReport(at, { ack, body = `${REPORT_BODY}\nFrom the developer: none\n`, ready = true, row } = {}) {
  const found = row ?? record(at);
  const first = ack ?? `ACK ${found.id} ${found.incarnation}`;
  const closing = ready ? `=== REPORT READY ${found.id} ===\n` : "";
  fs.writeFileSync(found.report, `${first}\n${body}\n${closing}`);
  return found.report;
}

/**
 * @param {string} cwd
 * @param {string[]} args
 */
function git(cwd, args) {
  execFileSync("git", ["-c", "user.name=t", "-c", "user.email=t@example.invalid", ...args], { cwd, stdio: "pipe" });
}

/**
 * A repository with one athlos and its job worktree.
 * @param {string} folder
 */
function jobRepository(folder) {
  const root = path.join(folder, "writes");
  const athlos = path.join(root, "_aitna", ".ergon", "C5-alpha", "1");
  fs.mkdirSync(athlos, { recursive: true });
  Project.addMarker(root);
  git(root, ["init", "-q"]);
  git(root, ["add", "AGENTS.md"]);
  git(root, ["commit", "-q", "-m", "init"]);
  const worktree = path.join(root, ".worktrees", "C5-alpha.1");
  git(root, ["worktree", "add", "-q", worktree, "-b", "_aitna/C5-alpha.1"]);
  Project.addMarker(worktree);
  return { root, worktree, athlos };
}

// R7: the style permits the target

/**
 * @param {string} style
 * @param {(request: CallRequest, registry: any, stored: any, site: Site) => CallResult} launcher
 */
function headless(style, launcher) {
  const { root, worktree, athlos } = jobRepository(tempDir("route-headless-"));
  const registry = /** @type {any} */ (loadRegistry(AGENTS, AKMON, root));
  registry.providers.fake = { argv: ["fake-carrier"] };
  const request = new CallRequest({
    callId: "call-0123456789",
    operation: "implement",
    target: launchTarget(AGENTS, registry, "fake", root),
    prompt: "do it",
  });
  const site = new Site({
    root: worktree,
    reportDir: path.join(worktree, "reports"),
    evaluations: evaluationsPath(root),
    env: {},
    lease: leaseContext(Date.now() / 1000),
  });
  const holder = { harness: "claude", sessionId: "s1", machine: os.hostname(), worktree };
  const work = { request, brief: path.join(worktree, "BRIEF.md"), site, style, holder };
  const outcome = routeHeadless(work, registry, {}, { agents: AGENTS, runtime: RUNTIME, launcher });
  return { root, athlos, outcome };
}

test("R7.1 the controlling style recommends a headless launch", () => {
  const { root, outcome } = headless("controlling", () => assert.fail("launched"));
  const text = outcome.lines.join("\n");
  assert.match(text, /nothing is launched/);
  assert.match(text, /BRIEF\.md/);
  assert.match(text, /command: fake-carrier/);
  const file = /** @type {string} */ (outcome.record);
  assert.equal(JSON.parse(fs.readFileSync(file, "utf8")).state, "draft");
  assert.ok(file.startsWith(path.join(root, "_aitna", ".local", "route")));
  assert.equal(outcome.result, null);
});

test("R7.3 the delegating style launches under the lease", () => {
  /** @type {string[]} */
  const held = [];
  const { athlos, outcome } = headless("delegating", (request, _registry, _stored, site) => {
    const folder = path.join(site.root, "..", "..", "_aitna", ".ergon", "C5-alpha", "1");
    held.push(/** @type {any} */ (readLease(path.resolve(folder), parkTexts())).holder.sessionId);
    return new CallResult(request.callId, 0, path.join(site.reportDir, "r.md"), null, /** @type {any} */ (null));
  });
  assert.deepEqual(held, ["s1"]);
  assert.equal(readLease(athlos, parkTexts()), null);
  assert.ok(outcome.lines[0].endsWith("r.md"));
  assert.equal(outcome.record, null);
});

test("R7.2 an autonomous run uses no live session", () => {
  const at = project();
  enroll(at);
  at.env.AKMON_ACTOR = "autonomous";
  const done = send(at);
  assert.equal(done.code, 1);
  assert.match(done.err, /autonomous/);
  assert.deepEqual(at.hc.calls("send"), []);
  assert.deepEqual(records(at), []);
  assert.equal(run(at, ["open", "new", "--harness", "claude", "--worktree", at.root]).code, 1);
  assert.deepEqual(at.hc.calls("run"), []);
});

// R9, R11: the ladder

test("R9.1 an unmeasured harness falls back", () => {
  const at = project();
  enroll(at, "bob", "opencode", ["--terminal", "t1", "--inbox"]);
  const done = send(at);
  assert.equal(done.code, 0);
  assert.match(done.out, /via inbox: sent/);
  assert.match(done.out, /wrapper: not measured for harness opencode/);
  assert.deepEqual(at.hc.calls("send"), []);
});

test("R11.2 no acknowledgement moves one rung down", () => {
  const at = project();
  enroll(at, "bob", "claude", ["--terminal", "t1", "--inbox"]);
  assert.equal(send(at).code, 0);
  const first = record(at);
  const early = send(at);
  assert.equal(early.code, 1);
  assert.match(early.err, /no acknowledgement is due until/);
  at.now += 301;
  let done = json(at, ["send", at.brief, "--to", "bob"]);
  assert.deepEqual([done.code, done.document.channel, done.document.result], [0, "inbox", "sent"]);
  assert.deepEqual([done.document.id, done.document.incarnation], [first.id, first.incarnation]);
  assert.equal(at.hc.calls("send").length, 1);
  at.now += 601;
  done = json(at, ["send", at.brief, "--to", "bob"]);
  assert.deepEqual([done.code, done.document.channel, done.document.result], [3, "manual", "handed"]);
});

test("R11.2 a deferred peer stays on its rung for the bound", () => {
  const at = project();
  enroll(at);
  at.hc.set({ t1: terminal("t1", { app: "claude-code", state: "idle" }) }, { send: 10 });
  assert.equal(send(at).code, 4);
  at.now += 100;
  assert.equal(send(at).code, 4);
  at.now += 201;
  assert.equal(send(at).code, 3);
});

test("R11.5 a native message is handed to the agent", () => {
  const at = project();
  at.env.CLAUDECODE = "1";
  enroll(at, "bob", "claude", ["--native", "bob-session"]);
  const done = send(at);
  assert.equal(done.code, 3);
  const found = record(at);
  assert.ok(done.out.includes('"bob-session"'));
  assert.ok(done.out.includes(`Read the brief at ${at.brief}.`));
  assert.ok(done.out.includes(`ACK ${found.id} 1`));
  assert.deepEqual(
    found.attempts.map((/** @type {any} */ item) => item.result),
    ["handed"],
  );
  assert.equal(status(at).state, "ready");
  assert.equal(run(at, ["sent", found.id, "--channel", "manual"]).code, 1);
  assert.equal(run(at, ["sent", found.id, "--channel", "native"]).code, 0);
  assert.equal(status(at).state, "sent");
});

// R12: the files decide

test("R12.1 no acknowledgement is unknown", () => {
  const at = project();
  enroll(at);
  assert.equal(send(at).code, 0);
  assert.equal(status(at).state, "sent");
  at.now += 301;
  assert.equal(status(at).state, "unknown");
});

test("R12.2 another id closes nothing", () => {
  const at = project();
  enroll(at);
  assert.equal(send(at).code, 0);
  const { id } = record(at);
  for (const first of ["ACK call-ffffffffff 1", `ACK ${id} 7`]) {
    writeReport(at, { ack: first });
    const view = status(at);
    assert.equal(view.state, "sent");
    assert.ok(view.notes[0].includes(first));
    assert.equal(run(at, ["accept", id]).code, 1);
  }
  const file = writeReport(at, { ready: false });
  fs.appendFileSync(file, "=== REPORT READY call-ffffffffff ===\n");
  const view = status(at);
  assert.equal(view.state, "working");
  assert.ok(view.notes[0].includes("call-ffffffffff"));
});

test("R12.3 a finished turn is not a report", () => {
  const at = project();
  enroll(at);
  assert.equal(send(at).code, 0);
  at.hc.set({ t1: terminal("t1", { app: "claude-code", state: "done" }) });
  writeReport(at, { ready: false });
  assert.equal(status(at).state, "working");
  assert.equal(run(at, ["wait", record(at).id, "--timeout", "5"]).code, 1);
});

test("R12.4 a cut report is working; a BOM and CRLF are allowed", () => {
  const at = project();
  enroll(at);
  assert.equal(send(at).code, 0);
  const { id } = record(at);
  const file = writeReport(at, { ready: false, body: "## Files changed\n\n=== REPORT READY" });
  assert.equal(status(at).state, "working");
  fs.writeFileSync(file, `﻿ACK ${id} 1\r\n${REPORT_BODY}\r\n=== REPORT READY ${id} ===\r\n\r\n`);
  assert.equal(status(at).state, "reported");
});

test("wait returns on a change and bounds", () => {
  const at = project();
  enroll(at);
  assert.equal(send(at).code, 0);
  const { id } = record(at);
  const start = at.now;
  assert.equal(run(at, ["wait", id, "--timeout", "7"]).code, 1);
  assert.equal(at.now - start, 7);
  at.sleep = (seconds) => {
    at.now += seconds;
    writeReport(at);
  };
  assert.equal(run(at, ["wait", id]).code, 0);
  assert.equal(run(at, ["wait", id, "--timeout", "111"]).code, 2);
  assert.equal(run(at, ["wait", id, "--timeout", "nan"]).code, 2);
  assert.equal(run(at, ["wait", id, "--timeout", "soon"]).code, 2);
});

test("wait after a deferred send returns at once", () => {
  const at = project();
  enroll(at);
  at.hc.set({ t1: terminal("t1", { app: "claude-code", state: "working" }) });
  assert.equal(send(at).code, 4);
  const start = at.now;
  assert.equal(run(at, ["wait", record(at).id, "--timeout", "60"]).code, 1);
  assert.equal(at.now, start);
});

// R13: one writer

test("R13.1 a started assignment is not sent again", () => {
  const at = project();
  enroll(at);
  assert.equal(send(at).code, 0);
  writeReport(at, { ready: false });
  at.now += 10_000;
  const done = send(at);
  assert.equal(done.code, 1);
  assert.match(done.err, /working/);
  assert.equal(at.hc.calls("send").length, 1);
});

test("R13.2 another peer needs a release", () => {
  const at = project();
  enroll(at);
  enroll(at, "eve", "claude", ["--inbox"]);
  assert.equal(send(at).code, 0);
  at.now += 301;
  const { id } = record(at);
  assert.equal(status(at).state, "unknown");
  const refused = send(at, [], { peer: "eve" });
  assert.equal(refused.code, 1);
  assert.ok(refused.err.includes(`route release ${id}`));
  assert.equal(run(at, ["release", id]).code, 0);
  assert.equal(send(at, [], { peer: "eve" }).code, 0);
  const found = record(at);
  assert.deepEqual([found.id, found.peer, found.incarnation], [id, "eve", 2]);
});

test("R13.3 work that writes holds its lease", () => {
  const at = project();
  const { root, worktree, athlos } = jobRepository(tempDir("route-writes-"));
  const brief = Project.addBrief(worktree, "job");
  at.now = Date.now() / 1000;
  assert.equal(run(at, ["enroll", "bob", "--harness", "claude", "--inbox"], { root: worktree }).code, 0);
  const sender = ["--session-provider", "claude", "--session-id", "s1"];
  const argv = ["send", brief, "--to", "bob", "--writes", "--worktree", worktree];
  const refused = run(at, [...sender, ...argv], { root: worktree });
  assert.equal(refused.code, 1);
  assert.ok(refused.err.includes("park hold C5 --number 1"));
  const assignments = path.join(root, "_aitna", ".local", "route", "assignments");
  assert.equal(fs.existsSync(assignments), false);
  assert.equal(run(at, [...sender, "send", brief, "--to", "bob", "--writes"], { root: worktree }).code, 1);
  const holder = { harness: "claude", sessionId: "s1", machine: os.hostname(), worktree };
  acquireLease(athlos, holder, parkTexts(), leaseContext(Date.now() / 1000));
  assert.equal(run(at, [...sender, ...argv], { root: worktree }).code, 0);
  // The records of a linked worktree are the main checkout's.
  assert.ok(fs.readdirSync(assignments).length > 0);
});

// R2 (places of work): the tree a send that writes is judged against

/**
 * @param {import("./routekit.test.mjs").Project} at
 * @param {string} root
 */
function enrollIn(at, root) {
  assert.equal(run(at, ["enroll", "bob", "--harness", "claude", "--inbox"], { root }).code, 0);
}

/**
 * @param {string} root
 * @param {string} session
 * @param {string} worktree
 * @param {number} [number]
 */
function holdAthlos(root, session, worktree, number = 1) {
  const folder = path.join(root, "_aitna", ".ergon", "C5-alpha", String(number));
  const holder = { harness: "claude", sessionId: session, machine: os.hostname(), worktree };
  acquireLease(folder, holder, parkTexts(), leaseContext(Date.now() / 1000));
  return folder;
}

/**
 * A brief whose Sources name nothing: the brief check passes for any worktree, so the write check is
 * what answers.
 * @param {string} root
 * @returns {string}
 */
function sourcelessBrief(root) {
  const file = path.join(root, "job", "BRIEF.md");
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, BRIEF.replace("- `docs/d.md@abc1234` — design", "none"));
  return file;
}

test("R2.1 a writer in the current tree", () => {
  const at = project();
  const { root } = jobRepository(tempDir("route-writes-tree-"));
  enrollIn(at, root);
  at.now = Date.now() / 1000;
  holdAthlos(root, "s1", root);
  const brief = sourcelessBrief(root);
  const done = run(
    at,
    ["--session-provider", "claude", "--session-id", "s1", "send", brief, "--to", "bob", "--writes"],
    {
      root,
    },
  );
  assert.equal(done.code, 0);
  assert.equal(fs.readdirSync(path.join(root, "_aitna", ".local", "route", "assignments")).length, 1);
});

test("R2.2 a tree the sender does not hold", () => {
  const at = project();
  const { root } = jobRepository(tempDir("route-writes-free-"));
  enrollIn(at, root);
  const brief = sourcelessBrief(root);
  const refused = run(
    at,
    ["--session-provider", "claude", "--session-id", "a", "send", brief, "--to", "bob", "--writes"],
    { root },
  );
  assert.equal(refused.code, 1);
  assert.ok(refused.err.includes("park hold --tree"));
  assert.equal(fs.existsSync(path.join(root, "_aitna", ".local", "route", "assignments")), false);
});

test("a write to a place that is no tree is refused", () => {
  const at = project();
  const { root, worktree } = jobRepository(tempDir("route-writes-notree-"));
  enrollIn(at, root);
  const brief = sourcelessBrief(root);
  const sender = ["--session-provider", "claude", "--session-id", "a"];
  for (const place of [path.join(root, "nope"), path.join(root, "AGENTS.md")]) {
    const refused = run(at, [...sender, "send", brief, "--to", "bob", "--writes", "--worktree", place], { root });
    assert.equal(refused.code, 1);
    assert.ok(refused.err.includes("not a folder"));
  }
  const other = path.join(path.dirname(root), "other");
  fs.mkdirSync(other);
  git(other, ["init", "-q"]);
  const nested = path.join(root, "nested");
  fs.mkdirSync(nested);
  git(nested, ["init", "-q"]);
  for (const place of [other, nested]) {
    const refused = run(at, [...sender, "send", brief, "--to", "bob", "--writes", "--worktree", place], { root });
    assert.equal(refused.code, 1);
    assert.ok(refused.err.includes("not a tree of the project"));
  }
  fs.rmSync(worktree, { recursive: true, force: true });
  const gone = run(at, [...sender, "send", brief, "--to", "bob", "--writes", "--worktree", worktree], { root });
  assert.equal(gone.code, 1);
  assert.ok(gone.err.includes("not a folder"));
  assert.equal(fs.existsSync(path.join(root, "_aitna", ".local", "route", "assignments")), false);
});

test("a write needs a named sender", () => {
  const at = project();
  enroll(at);
  for (const flags of [[], ["--session-provider", "claude"], ["--session-id", "s1"]]) {
    const refused = run(at, [...flags, "send", at.brief, "--to", "bob", "--writes"]);
    assert.equal(refused.code, 1);
    assert.ok(refused.err.includes("--session-provider"));
    assert.ok(refused.err.includes("--session-id"));
  }
  assert.deepEqual(records(at), []);
});

test("a write to a tree another session holds is refused", () => {
  const at = project();
  const { root } = jobRepository(tempDir("route-writes-other-"));
  enrollIn(at, root);
  holdAthlos(root, "z", root);
  const brief = sourcelessBrief(root);
  const sender = ["--session-provider", "claude", "--session-id", "a"];
  const refused = run(at, [...sender, "send", brief, "--to", "bob", "--writes"], { root });
  assert.equal(refused.code, 1);
  assert.ok(refused.err.includes("held by"));
  assert.ok(refused.err.includes("C5-alpha/1"));
  assert.ok(refused.err.includes("claude z"));
  // The sender's own lease of the tree does not pass another's.
  holdAthlos(root, "a", root, 2);
  const again = run(at, [...sender, "send", brief, "--to", "bob", "--writes"], { root });
  assert.equal(again.code, 1);
  assert.equal(fs.existsSync(path.join(root, "_aitna", ".local", "route", "assignments")), false);
});

test("a write to an unheld tree names the command", () => {
  const at = project();
  const { root, worktree } = jobRepository(tempDir("route-writes-unheld-"));
  enrollIn(at, root);
  const brief = sourcelessBrief(root);
  const sender = ["--session-provider", "claude", "--session-id", "a"];
  const job = run(at, [...sender, "send", brief, "--to", "bob", "--writes", "--worktree", worktree], { root });
  assert.equal(job.code, 1);
  assert.ok(job.err.includes("park hold C5 --number 1"));
  assert.ok(job.err.includes("run in it"));
  const odd = path.join(root, ".worktrees", "odd");
  git(root, ["worktree", "add", "-q", odd, "-b", "odd"]);
  const other = run(at, [...sender, "send", brief, "--to", "bob", "--writes", "--worktree", odd], { root });
  assert.equal(other.code, 1);
  assert.ok(other.err.includes("<ergon> --number <n>"));
  const main = run(at, [...sender, "send", brief, "--to", "bob", "--writes"], { root });
  assert.equal(main.code, 1);
  assert.ok(main.err.includes("park hold --tree"));
});

test("a project in a subfolder names the tree lease", () => {
  const at = project();
  const { root } = jobRepository(tempDir("route-writes-subfolder-"));
  const inner = path.join(root, "pkg");
  fs.mkdirSync(path.join(inner, "_aitna"), { recursive: true });
  fs.writeFileSync(path.join(inner, "AGENTS.md"), "# Agents\n");
  enrollIn(at, inner);
  const brief = sourcelessBrief(inner);
  const sender = ["--session-provider", "claude", "--session-id", "a"];
  const refused = run(at, [...sender, "send", brief, "--to", "bob", "--writes"], { root: inner });
  assert.equal(refused.code, 1);
  assert.ok(refused.err.includes("park hold --tree"), refused.err);
});

test("a broken lease file stops the write check", () => {
  const at = project();
  const { root, athlos } = jobRepository(tempDir("route-writes-broken-"));
  enrollIn(at, root);
  fs.writeFileSync(path.join(athlos, "HOLDER"), Buffer.from("---\nharness: \xff\n---\n", "latin1"));
  const brief = sourcelessBrief(root);
  const refused = run(
    at,
    ["--session-provider", "claude", "--session-id", "a", "send", brief, "--to", "bob", "--writes"],
    { root },
  );
  assert.equal(refused.code, 1);
  assert.ok(!refused.err.includes("Traceback"));
  assert.ok(refused.err.includes("lease"));
});

test("the write checks run on every send", () => {
  const at = project();
  const { root, athlos } = jobRepository(tempDir("route-writes-every-"));
  enrollIn(at, root);
  at.now = Date.now() / 1000;
  holdAthlos(root, "a", root);
  const brief = sourcelessBrief(root);
  const argv = ["--session-provider", "claude", "--session-id", "a", "send", brief, "--to", "bob", "--writes"];
  assert.equal(run(at, argv, { root }).code, 0);
  // Past the inbox bound, so the repeat is asked again; the rung below is manual.
  at.now += 1000;
  assert.equal(run(at, argv, { root }).code, 3);
  releaseLease(athlos);
  const refused = run(at, argv, { root });
  assert.equal(refused.code, 1);
  assert.ok(refused.err.includes("park hold --tree"));
});

test("the verbs that are not send do not ask", () => {
  const at = project();
  enroll(at);
  assert.equal(run(at, ["send", at.brief, "--to", "bob"]).code, 0);
  const { id } = record(at);
  assert.equal(run(at, ["wait", id, "--timeout", "0"]).code, 1);
  writeReport(at);
  const remarks = path.join(at.root, "remarks.txt");
  fs.writeFileSync(remarks, "again\n");
  assert.equal(run(at, ["return", id, "--remarks", remarks]).code, 0);
  writeReport(at);
  assert.equal(run(at, ["accept", id]).code, 0);
});

test("two sends at once make one assignment", () => {
  const at = project();
  enroll(at, "bob", "claude", ["--inbox"]);
  /** @type {number[]} */
  const second = [];
  // The second command runs while the first holds the brief's lock, inside its channel.
  const slow = () => {
    second.push(send(at).code);
    return new Attempt("inbox", Result.SENT, "ok");
  };
  assert.equal(run(at, ["send", at.brief, "--to", "bob"], { adapters: { inbox: slow } }).code, 0);
  assert.deepEqual(second, [1]);
  assert.equal(records(at).length, 1);
});

test("a stale lock is named for the developer", () => {
  const at = project();
  enroll(at, "bob", "claude", ["--inbox"]);
  at.now = Date.now() / 1000 + 10_000;
  const slow = () => {
    assert.match(send(at).err, /is older than 600 s/);
    return new Attempt("inbox", Result.SENT, "ok");
  };
  assert.equal(run(at, ["send", at.brief, "--to", "bob"], { adapters: { inbox: slow } }).code, 0);
});

test("two briefs cannot share a report", () => {
  const at = project();
  enroll(at);
  assert.equal(send(at).code, 0);
  const second = path.join(path.dirname(at.brief), "OTHER.md");
  fs.copyFileSync(at.brief, second);
  const refused = send(at, [], { brief: second });
  assert.equal(refused.code, 1);
  assert.match(refused.err, /belongs to open assignment/);
  assert.equal(send(at, ["--report", "elsewhere.md"], { brief: second }).code, 0);
});

// R14: enrolled peers

test("R14.1 a stranger is refused", () => {
  const at = project();
  const done = send(at, [], { peer: "mallory" });
  assert.equal(done.code, 1);
  assert.match(done.err, /route enroll mallory --harness/);
  assert.deepEqual(at.hc.calls(), []);
  assert.deepEqual(records(at), []);
});

test("R14.2 a changed session is refused", () => {
  for (const changed of [{ program: "bash" }, { cwd: "/elsewhere" }, { pid: 101 }]) {
    const at = project();
    enroll(at);
    at.hc.set({ t1: terminal("t1", { app: "claude-code", state: "idle", ...changed }) });
    const done = send(at);
    assert.equal(done.code, 1);
    assert.match(done.err, /another session or folder/);
    assert.deepEqual(at.hc.calls("send"), []);
    assert.deepEqual(records(at), []);
  }
});

test("R14.3 the controlling style asks before a live send", () => {
  const at = project();
  enroll(at);
  at.setStyle("controlling");
  const done = send(at);
  assert.equal(done.code, 1);
  assert.ok(done.err.includes("bob") && done.err.includes(at.brief) && done.err.includes("wrapper"));
  assert.deepEqual(at.hc.calls("send"), []);
  assert.deepEqual(records(at), []);
  assert.equal(send(at, ["--confirmed"]).code, 0);
  assert.equal(at.hc.calls("send").length, 1);
});

test("a worktree session obeys the main checkout's style", () => {
  const folder = tempDir("route-style-");
  const [primary, worktree] = [path.join(folder, "main"), path.join(folder, "wt")];
  Project.addMarker(primary);
  Project.addMarker(worktree);
  fs.mkdirSync(path.join(primary, "_aitna", ".local"));
  fs.writeFileSync(path.join(primary, "_aitna", ".local", "work.json"), '{"style": "controlling"}');
  assert.equal(styleOf(worktree, primary, null), "controlling");
});

test("R14.4 an opened session is left at its dialog", () => {
  const at = project();
  at.hc.set({ t9: terminal("t9", { program: "codex" }) });
  const done = run(at, ["open", "new", "--harness", "codex", "--worktree", at.root]);
  assert.equal(done.code, 0);
  assert.match(done.out, /terminal t9/);
  assert.match(done.out, /answers what it asks/);
  const [started] = at.hc.calls("run");
  assert.deepEqual(started.slice(-3), ["--cwd", at.root, "codex"]);
  assert.ok(!started.some((item) => item.startsWith("--dangerously") || item === "--yolo"));
  assert.ok(at.hc.calls().every((call) => call[0] === "run" || call[0] === "get"));
  const { peers } = JSON.parse(fs.readFileSync(path.join(stateDir(at), "peers.json"), "utf8"));
  assert.equal(peers.new.terminal, "t9");
  assert.equal(peers.new.identity.program, "codex");
});

test("an idle opened session is reported idle", () => {
  const at = project();
  at.hc.set({ t9: terminal("t9", { app: "claude-code", state: "idle" }) });
  const argv = ["open", "new", "--harness", "claude", "--worktree", at.root, "--model", "x-1"];
  const done = run(at, argv);
  assert.equal(done.code, 0);
  assert.match(done.out, /it is idle/);
  assert.deepEqual(at.hc.calls("run")[0].slice(-3), ["claude", "--model", "x-1"]);
});

// R15: a result is accepted by the head, in bounded rounds

test("R15.1 acceptance closes and writes one row", () => {
  const at = project();
  enroll(at);
  assert.equal(send(at).code, 0);
  const { id } = record(at);
  const rows = evaluationsPath(at.root);
  writeReport(at, { body: "## Files changed\n\n- x\n" });
  const refused = run(at, ["accept", id]);
  assert.equal(refused.code, 1);
  assert.match(refused.err, /section Gates is missing/);
  assert.equal(fs.existsSync(rows), false);
  writeReport(at);
  at.now += 5;
  const done = run(at, ["accept", id]);
  assert.equal(done.code, 0);
  assert.match(done.out, /nothing is committed/);
  const [row, ...others] = readEvaluations(rows);
  assert.deepEqual(others, []);
  assert.deepEqual([row.callId, row.targetKind, row.carrier, row.model], [id, "live-session", "claude", "unknown"]);
  assert.equal(row.wallMs, 5000);
  assert.equal(status(at).state, "accepted");
  assert.equal(run(at, ["accept", id]).code, 1);
  assert.equal(readEvaluations(rows).length, 1);
});

test("R15.2 remarks open two rounds at most", () => {
  const at = project();
  enroll(at);
  assert.equal(send(at).code, 0);
  const { id } = record(at);
  const remarks = path.join(at.root, "remarks.txt");
  fs.writeFileSync(remarks, "do it again\n");
  const argv = ["return", id, "--remarks", remarks];
  assert.equal(run(at, argv).code, 1);
  for (const round of [1, 2]) {
    writeReport(at);
    assert.equal(run(at, argv).code, 0);
    const written = path.join(path.dirname(at.brief), `BRIEF-remarks-${id}-${round}.md`);
    assert.equal(fs.readFileSync(written, "utf8"), "do it again\n");
    const line = at.hc.calls("send").at(-1)?.[2] ?? "";
    assert.ok(line.includes(`ACK ${id} ${round + 1}`) && line.includes(written));
    assert.equal(status(at).state, "sent");
  }
  writeReport(at);
  const third = run(at, argv);
  assert.equal(third.code, 1);
  assert.match(third.err, /no third return/);
  assert.equal(at.hc.calls("send").length, 3);
});

test("a remarks file already there is not replaced", () => {
  const at = project();
  enroll(at);
  assert.equal(send(at).code, 0);
  const { id } = record(at);
  writeReport(at);
  const taken = path.join(path.dirname(at.brief), `BRIEF-remarks-${id}-1.md`);
  fs.writeFileSync(taken, "earlier\n");
  const remarks = path.join(at.root, "remarks.txt");
  fs.writeFileSync(remarks, "again\n");
  const done = run(at, ["return", id, "--remarks", remarks]);
  assert.equal(done.code, 1);
  assert.equal(done.err, `route: the remarks file ${taken} is already there; move it away and return again\n`);
  assert.equal(fs.readFileSync(taken, "utf8"), "earlier\n");
});

test("a controlling return is recorded and not sent", () => {
  const at = project();
  enroll(at);
  assert.equal(send(at).code, 0);
  writeReport(at);
  at.setStyle("controlling");
  const remarks = path.join(at.root, "remarks.txt");
  fs.writeFileSync(remarks, "again\n");
  assert.equal(run(at, ["return", record(at).id, "--remarks", remarks]).code, 1);
  assert.equal(at.hc.calls("send").length, 1);
  assert.equal(status(at).state, "returned");
  assert.equal(send(at, ["--confirmed"]).code, 0);
});

// enrolment and bad input

test("enrolment is listed and changed only with --replace", () => {
  const at = project();
  enroll(at, "bob", "claude", ["--terminal", "t1", "--inbox", "--native", "n"]);
  assert.match(run(at, ["peers"]).out, /channels=native,wrapper,inbox,manual/);
  assert.equal(run(at, ["enroll", "bob", "--harness", "codex"]).code, 1);
  assert.equal(run(at, ["enroll", "bob", "--harness", "codex", "--replace"]).code, 0);
  assert.equal(run(at, ["enroll", "eve", "--harness", "claude", "--terminal", "t404"]).code, 1);
  assert.ok(!run(at, ["peers"]).out.includes("eve"));
});

test("bad input is refused before the wrapper is run", () => {
  /** @type {[string[], number][]} */
  const cases = [
    [["enroll", "../x", "--harness", "claude"], 2],
    [["enroll", "a b", "--harness", "claude"], 2],
    [["enroll", "bob", "--harness", "claude", "--terminal=--force"], 2],
    [["open", "bob", "--harness", "claude", "--worktree", ".", "--model=--yolo"], 2],
    [["accept", "../../etc"], 2],
    [["status", "call-zzz"], 2],
    [["status", "call-0000000000"], 1],
    [["send", "BRIEF.md"], 2],
    [["sent", "call-0000000000", "--channel", "wrapper"], 2],
    [["keys"], 2],
  ];
  const at = project();
  for (const [argv, code] of cases) {
    assert.equal(run(at, argv).code, code, argv.join(" "));
  }
  assert.deepEqual(at.hc.calls(), []);
});

test("a brief that breaks its contract is not sent", () => {
  const at = project();
  enroll(at);
  fs.writeFileSync(at.brief, "# Brief\n");
  const done = send(at);
  assert.equal(done.code, 1);
  assert.match(done.err, /section Goal is missing/);
  assert.deepEqual(at.hc.calls("send"), []);
});

// R16: a peer's card reaches it with every assignment

test("R16.1 the line names the card", () => {
  const at = project();
  enroll(at);
  assert.equal(send(at).code, 0);
  const first = at.hc.calls("send").at(-1)?.[2] ?? "";
  assert.ok(!first.includes("cards/bob.md"));
  const card = path.join(stateDir(at), "cards", "bob.md");
  fs.mkdirSync(path.dirname(card), { recursive: true });
  fs.writeFileSync(card, "show the whole output\n");
  writeReport(at);
  const remarks = path.join(at.root, "remarks.txt");
  fs.writeFileSync(remarks, "again\n");
  const id = record(at).id;
  assert.equal(run(at, ["return", id, "--remarks", remarks]).code, 0);
  const line = at.hc.calls("send").at(-1)?.[2] ?? "";
  const written = path.join(path.dirname(at.brief), `BRIEF-remarks-${id}-1.md`);
  assert.ok(line.includes(card) && line.indexOf(card) < line.indexOf(written));
});

test("R16.2 a long card is refused", () => {
  const at = project();
  enroll(at);
  const card = path.join(stateDir(at), "cards", "bob.md");
  fs.mkdirSync(path.dirname(card), { recursive: true });
  fs.writeFileSync(card, Array.from({ length: 41 }, (_, n) => `line ${n}`).join("\n"));
  const done = send(at);
  assert.equal(done.code, 1);
  assert.ok(done.err.includes(`the card ${card} holds 41 lines; the bound is 40`));
  assert.deepEqual(at.hc.calls("send"), []);
  assert.deepEqual(records(at), []);
});

// R18: the developer's word in the session reaches the head

/**
 * A new brief sent to the enrolled peer, its report written with `body`; the assignment's id.
 * @param {Project} at
 * @param {string} folder
 * @param {string} body
 */
function freshReport(at, folder, body) {
  const brief = Project.addBrief(at.root, folder);
  assert.equal(send(at, [], { brief }).code, 0);
  const found = records(at).filter((item) => item.brief === brief);
  assert.equal(found.length, 1);
  const { id, incarnation, report } = found[0];
  fs.writeFileSync(report, `ACK ${id} ${incarnation}\n${body}\n=== REPORT READY ${id} ===\n`);
  return id;
}

test("R18.2 the report says what the developer said", () => {
  const at = project();
  enroll(at);
  const rows = evaluationsPath(at.root);

  let id = freshReport(at, "job1", REPORT_BODY);
  let done = run(at, ["accept", id]);
  assert.equal(done.code, 1);
  assert.match(done.err, /names no "From the developer:" line/);
  assert.equal(json(at, ["status", id]).document.state, "reported");
  assert.equal(fs.existsSync(rows), false);

  id = freshReport(at, "job2", `${REPORT_BODY}\nFrom the developer:\n`);
  done = run(at, ["accept", id]);
  assert.equal(done.code, 1);
  assert.match(done.err, /names no "From the developer:" line/);

  id = freshReport(at, "job3", `${REPORT_BODY}\n\`\`\`\nFrom the developer: none\n\`\`\`\n`);
  done = run(at, ["accept", id]);
  assert.equal(done.code, 1);
  assert.match(done.err, /names no "From the developer:" line/);

  const broken = REPORT_BODY.replace("## Gates\n\n- pytest → exit 0\n", "");
  id = freshReport(at, "job4", broken);
  done = run(at, ["accept", id]);
  assert.equal(done.code, 1);
  assert.match(done.err, /section Gates is missing/);
  assert.ok(!done.err.includes("From the developer:"));

  id = freshReport(at, "job5", `${REPORT_BODY}\nFrom the developer: none\n`);
  done = run(at, ["accept", id]);
  assert.equal(done.code, 0);
  assert.equal(done.out, `accepted ${id}; nothing is committed\n`);

  const listed = `${REPORT_BODY}\n- From the developer: keep the card\n* From the developer: show the output\n`;
  id = freshReport(at, "job6", listed);
  done = run(at, ["accept", id]);
  assert.equal(done.code, 0);
  assert.equal(
    done.out,
    `accepted ${id}; nothing is committed\nthe developer said: keep the card\nthe developer said: show the output\n`,
  );

  id = freshReport(at, "job7", `${REPORT_BODY}\nFrom the developer: none\nFrom the developer: do it\n`);
  done = run(at, ["accept", id]);
  assert.equal(done.code, 0);
  assert.equal(done.out, `accepted ${id}; nothing is committed\nthe developer said: do it\n`);

  assert.equal(readEvaluations(rows).length, 3);
});

test("R18.2 the fence follows CommonMark", () => {
  const at = project();
  enroll(at);
  const rows = evaluationsPath(at.root);

  // A line of inline code opens no fence, so the good line below it counts.
  const inline = `${REPORT_BODY}\n\`\`\` \`code\` \`\`\` more text\nFrom the developer: none\n`;
  const id = freshReport(at, "job8", inline);
  const done = run(at, ["accept", id]);
  assert.equal(done.code, 0);
  assert.equal(done.out, `accepted ${id}; nothing is committed\n`);

  // A tilde fence hides its lines, as a backtick fence does.
  const tilded = freshReport(at, "job9", `${REPORT_BODY}\n~~~\nFrom the developer: none\n~~~\n`);
  const tilde = run(at, ["accept", tilded]);
  assert.equal(tilde.code, 1);
  assert.match(tilde.err, /names no "From the developer:" line/);

  // A closing fence is the same character and at least the opening's length.
  const short = freshReport(at, "job10", `${REPORT_BODY}\n\`\`\`\`\n\`\`\`\nFrom the developer: none\n\`\`\`\`\n`);
  const shorter = run(at, ["accept", short]);
  assert.equal(shorter.code, 1);
  assert.match(shorter.err, /names no "From the developer:" line/);

  // An unclosed fence runs to the end of the report.
  const open = freshReport(at, "job11", `${REPORT_BODY}\n\`\`\`\nFrom the developer: none\n`);
  const unclosed = run(at, ["accept", open]);
  assert.equal(unclosed.code, 1);
  assert.match(unclosed.err, /names no "From the developer:" line/);

  // White space before a fence counts, at any depth, and trailing white space closes it.
  const padded = freshReport(at, "job12", `${REPORT_BODY}\n   \`\`\`\nFrom the developer: none\n      \`\`\`   \n`);
  const spaced = run(at, ["accept", padded]);
  assert.equal(spaced.code, 1);
  assert.match(spaced.err, /names no "From the developer:" line/);

  assert.equal(readEvaluations(rows).length, 1);
});

test("the card is read once in a send", () => {
  const at = project();
  enroll(at);
  const card = path.join(stateDir(at), "cards", "bob.md");
  fs.mkdirSync(path.dirname(card), { recursive: true });
  fs.writeFileSync(card, "one line\n");
  /** @type {string[]} */
  const sent = [];
  /** Deliver, and change the card while delivering: the sent line was built before this. */
  const adapter = /** @type {import("./delivery.mjs").Adapter} */ (
    (_endpoint, line, _bound) => {
      sent.push(line);
      fs.writeFileSync(card, Array.from({ length: 50 }, (_, n) => `line ${n}`).join("\n"));
      return new Attempt("wrapper", Result.SENT, "typed");
    }
  );
  const done = run(at, ["send", at.brief, "--to", "bob", "--json"], { adapters: { wrapper: adapter } });
  assert.equal(done.code, 0);
  assert.equal(/** @type {any} */ (JSON.parse(done.out)).line, sent[0]);
});

// R17: the fill and the advice, between assignments

/**
 * A contract brief under `meta/.ergon/<ergon>/<step>/`.
 * @param {Project} at
 * @param {string} ergon
 * @param {string} step
 */
function ergonBrief(at, ergon, step) {
  return Project.addBrief(at.root, path.join("meta", ".ergon", ergon, step));
}

/**
 * One Claude record of the peer's session: the assignment's ack in its own tool call, then the fill.
 * @param {Project} at
 * @param {number} tokens
 * @param {string} [name]
 */
function peerCall(at, tokens, name = "s1") {
  const found = record(at);
  const home = path.join(at.root, "claude-home");
  const directory = path.join(home, "projects", mungedProjectDir(at.root));
  fs.mkdirSync(directory, { recursive: true });
  const ack = `ACK ${found.id} ${found.incarnation}`;
  const lines = [
    {
      type: "assistant",
      message: { model: "claude-x", content: [{ type: "tool_use", name: "Write", input: { content: ack } }] },
    },
    {
      type: "assistant",
      message: {
        model: "claude-x",
        content: [{ type: "text", text: "done" }],
        usage: { input_tokens: tokens, cache_read_input_tokens: 0, cache_creation_input_tokens: 0 },
      },
    },
  ];
  fs.writeFileSync(path.join(directory, `${name}.jsonl`), lines.map((line) => JSON.stringify(line)).join("\n") + "\n");
  at.env.CLAUDE_CONFIG_DIR = home;
}

/**
 * Send, report, accept one assignment of `brief`; it stands accepted.
 * @param {Project} at
 * @param {string} brief
 * @returns {string} the assignment's id
 */
function cared(at, brief) {
  enroll(at, "bob", "claude", ["--inbox"]);
  assert.equal(send(at, [], { brief }).code, 0);
  writeReport(at);
  const identifier = record(at).id;
  assert.equal(run(at, ["accept", identifier]).code, 0);
  return identifier;
}

test("R17.1 care follows the table", () => {
  const at = project();
  const brief = ergonBrief(at, "E1-x", "1");
  cared(at, brief);
  const same = ergonBrief(at, "E1-x", "2");
  const other = ergonBrief(at, "E2-y", "1");

  peerCall(at, 199_999);
  let done = json(at, ["care", "bob", "--next", same]);
  assert.equal(done.code, 0);
  assert.deepEqual(
    [done.document.advice, done.document.fill, done.document.window, done.document.threshold],
    ["go on", 199_999, null, 200_000],
  );
  assert.equal(done.document.reason, "the fill is under the threshold");

  peerCall(at, 200_000);
  done = json(at, ["care", "bob", "--next", same]);
  assert.equal(done.document.advice, "compact");
  assert.equal(done.document.reason, "the head does it and asks the developer first when they may have written there");

  peerCall(at, 199_999);
  done = json(at, ["care", "bob", "--next", other]);
  assert.deepEqual([done.document.advice, done.document.reason], ["clear", "the developer decides, each time"]);

  peerCall(at, 200_000);
  done = json(at, ["care", "bob", "--next", other]);
  assert.equal(done.document.advice, "clear");

  // The advice changes nothing: the assignment still stands accepted.
  assert.equal(status(at).state, "accepted");
});

test("R17.2 an unknown fill advises nothing", () => {
  const at = project();
  const brief = ergonBrief(at, "E1-x", "1");
  const identifier = cared(at, brief);
  at.env.CLAUDE_CONFIG_DIR = path.join(at.root, "empty-home");
  const same = ergonBrief(at, "E1-x", "2");

  let done = json(at, ["care", "bob", "--next", same]);
  assert.equal(done.code, 0);
  assert.deepEqual(
    [done.document.fill, done.document.window, done.document.estimated, done.document.threshold],
    [null, null, false, 200_000],
  );
  assert.equal(done.document.advice, "go on");
  assert.equal(done.document.reason, "nothing is compacted without a known fill");

  const text = run(at, ["care", "bob", "--next", same]);
  assert.equal(text.code, 0);
  assert.ok(
    text.out.startsWith(`bob: fill unknown (no session record of bob holds the acknowledgement of ${identifier})`),
  );
  assert.equal(text.out.split("\n")[1], "advice: go on — nothing is compacted without a known fill");

  done = json(at, ["care", "bob"]);
  assert.equal(done.document.advice, "go on");
  assert.equal(done.document.reason, "no next was given; nothing is compacted without a known fill");
});

test("care waits while an assignment is open", () => {
  const at = project();
  const brief = ergonBrief(at, "E1-x", "1");
  enroll(at, "bob", "claude", ["--inbox"]);
  assert.equal(send(at, [], { brief }).code, 0);
  const identifier = record(at).id;
  at.env.CLAUDE_CONFIG_DIR = path.join(at.root, "empty-home");

  let done = json(at, ["care", "bob"]);
  assert.equal(done.code, 0);
  assert.equal(done.document.advice, "wait");
  assert.ok(done.document.reason.includes(identifier));

  writeReport(at);
  assert.equal(run(at, ["accept", identifier]).code, 0);
  done = json(at, ["care", "bob"]);
  assert.equal(done.document.advice, "go on");
});

// R17.3 to R17.5, R18.1: the compact and clear acts, between assignments

/**
 * @param {Project} at
 * @param {string} [peer]
 */
function careFile(at, peer = "bob") {
  return path.join(stateDir(at), "care", `${peer}.json`);
}

/**
 * @param {Project} at
 */
function peerCallPath(at) {
  const home = path.join(at.root, "claude-home");
  return path.join(home, "projects", mungedProjectDir(at.root), "s1.jsonl");
}

/**
 * @param {Project} at
 * @param {number} tokens
 */
function compactRecord(at, tokens) {
  fs.appendFileSync(
    peerCallPath(at),
    JSON.stringify({ type: "system", subtype: "compact_boundary", compactMetadata: { postTokens: tokens } }) + "\n",
  );
}

/**
 * @param {Project} at
 * @param {number} [tokens]
 * @param {{turn?: number, name?: string, harness?: string}} [how]
 */
function terminalPeer(at, tokens = 250_000, { turn = 5, name = "bob", harness = "claude" } = {}) {
  at.hc.set({ t1: { ...terminal("t1", { app: "claude-code", state: "idle" }), turn } });
  enroll(at, name, harness, ["--terminal", "t1"]);
  const brief = ergonBrief(at, "E1-x", "1");
  assert.equal(send(at, [], { peer: name, brief }).code, 0);
  if (tokens !== null) {
    peerCall(at, tokens);
  }
  writeReport(at);
  assert.equal(run(at, ["accept", record(at).id]).code, 0);
  return brief;
}

/**
 * Drops the fake hc's call log, so the act under test stands alone.
 * @param {Project} at
 */
function settled(at) {
  fs.rmSync(path.join(at.hc.folder, "calls.jsonl"), { force: true });
}

test("no care during an assignment", () => {
  const at = project();
  const brief = ergonBrief(at, "E1-x", "1");
  enroll(at, "bob", "claude", ["--inbox"]);
  assert.equal(send(at, [], { brief }).code, 0);
  const identifier = record(at).id;
  for (const verb of ["compact", "clear"]) {
    const done = run(at, [verb, "bob"]);
    assert.equal(done.code, 1);
    assert.ok(done.err.includes(`assignment ${identifier} is open`));
  }
  writeReport(at);
  for (const verb of ["compact", "clear"]) {
    assert.equal(run(at, [verb, "bob"]).code, 1);
  }
  assert.deepEqual(at.hc.calls("send"), []);
});

test("clear needs consent", () => {
  const at = project();
  terminalPeer(at);
  settled(at);
  for (const style of ["delegating", "controlling"]) {
    at.setStyle(style);
    const done = run(at, ["clear", "bob"]);
    assert.equal(done.code, 1);
    assert.ok(done.err.includes("clear always needs the developer's word"));
  }
  assert.deepEqual(at.hc.calls("send"), []);
});

test("an unprobed harness is handed", () => {
  const at = project();
  enroll(at, "cx", "codex", ["--terminal", "t1"]);
  let done = run(at, ["compact", "cx"]);
  assert.equal(done.code, 3);
  assert.equal(done.out, "handed: the developer types /compact into the session of cx between assignments\n");
  enroll(at, "other", "opencode", ["--terminal", "t1"]);
  done = run(at, ["clear", "other"]);
  assert.equal(done.code, 3);
  assert.ok(done.out.includes("no probed command"));
  enroll(at, "plain", "claude", ["--inbox"]);
  done = run(at, ["compact", "plain"]);
  assert.equal(done.code, 3);
  assert.equal(done.out, "handed: the developer types /compact into the session of plain between assignments\n");
  assert.deepEqual(at.hc.calls("send"), []);
});

test("a foreign turn asks first", () => {
  const at = project();
  terminalPeer(at);
  settled(at);
  const idle = (/** @type {number | undefined} */ turn) => ({
    ...terminal("t1", { app: "claude-code", state: "idle" }),
    ...(turn === undefined ? {} : { turn }),
  });
  at.hc.set({ t1: idle(6) });
  const done = run(at, ["compact", "bob"]);
  assert.equal(done.code, 1);
  assert.ok(done.err.includes("turn count is 6, kept 5"));
  at.hc.set({ t1: idle(4) });
  assert.ok(run(at, ["compact", "bob"]).err.includes("turn count is 4, kept 5"));
  at.hc.set({ t1: idle(undefined) });
  assert.ok(run(at, ["compact", "bob"]).err.includes("turn count is none, kept 5"));
  fs.unlinkSync(careFile(at));
  at.hc.set({ t1: idle(5) });
  assert.ok(run(at, ["compact", "bob"]).err.includes("turn count is 5, kept none"));
  assert.deepEqual(at.hc.calls("send"), []);
});

test("the care acts refuse what the rest refuses", () => {
  const at = project();
  at.env.AKMON_ACTOR = "autonomous";
  for (const verb of ["compact", "clear"]) {
    const done = run(at, [verb, "bob"]);
    assert.equal(done.code, 1);
    assert.ok(done.err.includes("autonomous"));
  }
  delete at.env.AKMON_ACTOR;
  for (const verb of ["compact", "clear"]) {
    assert.equal(run(at, [verb, "no such name!"]).code, 2);
    const stranger = run(at, [verb, "nobody"]);
    assert.equal(stranger.code, 1);
    assert.ok(stranger.err.includes("nobody is not enrolled"));
  }
});

test("a terminal that changed refuses the act", () => {
  const at = project();
  terminalPeer(at);
  settled(at);
  at.hc.set({ t1: { ...terminal("t1", { app: "claude-code", state: "idle", pid: 999 }), turn: 5 } });
  for (const verb of ["compact", "clear"]) {
    const done = run(at, [verb, "bob"]);
    assert.equal(done.code, 1);
    assert.ok(done.err.includes("now runs another session"));
  }
  at.hc.set({});
  assert.ok(run(at, ["compact", "bob"]).err.includes("cannot be identified"));
  assert.deepEqual(at.hc.calls("send"), []);
});

test("compact asks under controlling and unknown fill", () => {
  const at = project();
  terminalPeer(at);
  settled(at);
  at.setStyle("controlling");
  const controlling = run(at, ["compact", "bob"]);
  assert.equal(controlling.code, 1);
  assert.ok(controlling.err.includes("controlling style: nothing is typed"));
  assert.ok(controlling.err.includes("Would type /compact into the session of bob"));
  at.setStyle("delegating");
  at.env.CLAUDE_CONFIG_DIR = path.join(at.root, "empty-home");
  const unknown = run(at, ["compact", "bob"]);
  assert.equal(unknown.code, 1);
  assert.ok(unknown.err.includes("the fill of bob is unknown"));
  assert.deepEqual(at.hc.calls("send"), []);
});

test("a busy session defers the act", () => {
  const at = project();
  terminalPeer(at);
  settled(at);
  at.hc.set({ t1: { ...terminal("t1", { app: "claude-code", state: "working" }), turn: 5 } });
  const done = run(at, ["compact", "bob"]);
  assert.equal(done.code, 4);
  assert.equal(done.out, "the session is busy or waits for an answer; nothing was typed\n");
  assert.deepEqual(at.hc.calls("send"), []);
});

test("compact types and watches the record", () => {
  const at = project();
  // The clock stands in 2026, so the old clear below is earlier than the delivery and is not a clear.
  at.now = 1_767_225_600;
  terminalPeer(at);
  settled(at);
  fs.writeFileSync(careFile(at), '{"turn": 5, "cleared_at": "2020-01-01T00:00:00+00:00"}\n');
  const done = run(at, ["compact", "bob"], {
    adapters: {
      wrapper: () => {
        compactRecord(at, 12_000);
        return new Attempt("wrapper", Result.SENT, "typed");
      },
    },
  });
  assert.equal(done.code, 0);
  assert.equal(done.out, "typed /compact into the session of bob between two turns\nfill 250000 → 12000 (estimate)\n");
  assert.equal(at.now, 1_767_225_600);
  assert.deepEqual(JSON.parse(fs.readFileSync(careFile(at), "utf8")), {
    turn: 5,
    cleared_at: "2020-01-01T00:00:00+00:00",
  });
});

test("compact that sees no compaction", () => {
  const at = project();
  terminalPeer(at);
  settled(at);
  const done = run(at, ["compact", "bob"], {
    adapters: { wrapper: () => new Attempt("wrapper", Result.SENT, "typed") },
  });
  assert.equal(done.code, 1);
  assert.equal(done.out, "typed /compact into the session of bob; the record shows no compaction yet\n");
  assert.equal(at.now, 1_000_000 + 120);
  assert.equal(JSON.parse(fs.readFileSync(careFile(at), "utf8")).turn, 5);
});

test("clear types and care reads the stamp", () => {
  const at = project();
  terminalPeer(at);
  settled(at);
  const done = run(at, ["clear", "bob", "--confirmed"]);
  assert.equal(done.code, 0);
  assert.equal(done.out, "typed /clear into the session of bob; the fill is known again after the next assignment\n");
  const care = JSON.parse(fs.readFileSync(careFile(at), "utf8"));
  assert.equal(care.turn, 5);
  assert.ok(care.cleared_at !== "");

  const same = ergonBrief(at, "E1-x", "2");
  const other = ergonBrief(at, "E2-y", "1");
  const identifier = record(at).id;
  let counsel = json(at, ["care", "bob", "--next", other]);
  assert.deepEqual(
    [counsel.code, counsel.document.advice, counsel.document.fill, counsel.document.estimated],
    [0, "go on", null, false],
  );
  assert.equal(
    counsel.document.reason,
    "the session was cleared since the last assignment; every next brief starts with a known fill",
  );
  const text = run(at, ["care", "bob"]);
  assert.ok(text.out.startsWith(`bob: fill unknown (cleared since the assignment ${identifier})`));
  counsel = json(at, ["care", "bob", "--next", same]);
  assert.equal(counsel.document.advice, "go on");

  // The wait rule still comes first: a new open assignment makes the advice wait.
  const brief3 = ergonBrief(at, "E1-x", "3");
  assert.equal(send(at, [], { brief: brief3 }).code, 0);
  assert.equal(json(at, ["care", "bob"]).document.advice, "wait");
});

test("accept keeps the count", () => {
  const at = project();
  at.hc.set({ t1: { ...terminal("t1", { app: "claude-code", state: "idle" }), turn: 5 } });
  enroll(at, "bob", "claude", ["--terminal", "t1"]);
  assert.equal(send(at).code, 0);
  writeReport(at);
  assert.equal(run(at, ["accept", record(at).id]).code, 0);
  assert.deepEqual(JSON.parse(fs.readFileSync(careFile(at), "utf8")), { turn: 5, cleared_at: "" });

  // A peer with no terminal keeps null.
  enroll(at, "carol", "claude", ["--inbox"]);
  const brief2 = ergonBrief(at, "E1-x", "2");
  assert.equal(send(at, [], { peer: "carol", brief: brief2 }).code, 0);
  const carol = records(at).find((row) => row.peer === "carol");
  writeReport(at, { row: carol });
  assert.equal(run(at, ["accept", carol.id]).code, 0);
  assert.deepEqual(JSON.parse(fs.readFileSync(careFile(at, "carol"), "utf8")), { turn: null, cleared_at: "" });

  // The wrapper does not answer: null is kept and the acceptance succeeds all the same.
  at.env.PATH = "/nowhere";
  const brief3 = ergonBrief(at, "E1-x", "3");
  assert.equal(send(at, [], { brief: brief3 }).code, 3);
  const bob = records(at).find((row) => row.peer === "bob" && row.brief === brief3);
  writeReport(at, { row: bob });
  assert.equal(run(at, ["accept", bob.id]).code, 0);
  assert.deepEqual(JSON.parse(fs.readFileSync(careFile(at), "utf8")), { turn: null, cleared_at: "" });
});

test("a broken care file is refused", () => {
  const at = project();
  terminalPeer(at);
  settled(at);
  fs.writeFileSync(careFile(at), "{broken");
  for (const args of [
    ["care", "bob"],
    ["compact", "bob"],
    ["clear", "bob", "--confirmed"],
  ]) {
    const done = run(at, args);
    assert.equal(done.code, 1);
    assert.ok(done.err.includes("not a usable record"));
  }
  assert.deepEqual(at.hc.calls("send"), []);
});

test("enrolling again removes the care file", () => {
  const at = project();
  terminalPeer(at);
  assert.ok(fs.existsSync(careFile(at)));
  assert.equal(run(at, ["enroll", "bob", "--harness", "claude", "--terminal", "t1", "--replace"]).code, 0);
  assert.equal(fs.existsSync(careFile(at)), false);
});

// Round 2: the seven defects of the remarks

test("compact after a clear asks and never watches", () => {
  const at = project();
  terminalPeer(at);
  assert.equal(run(at, ["clear", "bob", "--confirmed"]).code, 0);
  settled(at);
  // Without the word the fill reads unknown — cleared since — so the compact asks.
  let done = run(at, ["compact", "bob"]);
  assert.equal(done.code, 1);
  assert.ok(done.err.includes("the fill of bob is unknown"));
  // With the word it types, does not watch, keeps the count, and shows no compaction at once.
  done = run(at, ["compact", "bob", "--confirmed"]);
  assert.equal(done.code, 1);
  assert.equal(done.out, "typed /compact into the session of bob; the record shows no compaction yet\n");
  assert.equal(at.now, 1_000_000);
  assert.equal(JSON.parse(fs.readFileSync(careFile(at), "utf8")).turn, 5);
});

test("a cleared old compaction is never the new one", () => {
  const at = project();
  terminalPeer(at);
  compactRecord(at, 9000);
  assert.equal(run(at, ["clear", "bob", "--confirmed"]).code, 0);
  settled(at);
  const done = run(at, ["compact", "bob", "--confirmed"]);
  assert.equal(done.code, 1);
  assert.ok(done.out.includes("shows no compaction yet"));
  assert.ok(!done.out.includes("9000"));
  assert.equal(at.now, 1_000_000); // the old record is never watched
});

test("an act and a send exclude each other", () => {
  const at = project();
  terminalPeer(at);
  settled(at);
  /** @type {number[]} */
  const refused = [];
  const done = run(at, ["send", at.brief, "--to", "bob"], {
    adapters: {
      wrapper: () => {
        // While the send delivers, an act must be refused.
        refused.push(run(at, ["compact", "bob"]).code);
        return new Attempt("wrapper", Result.SENT, "typed");
      },
    },
  });
  assert.equal(done.code, 0);
  assert.deepEqual(refused, [1]);
  // A send while an act holds the peer's lock is refused and writes no assignment.
  const locks = path.join(stateDir(at), "locks");
  fs.mkdirSync(locks, { recursive: true });
  fs.writeFileSync(path.join(locks, `${sha256Hex("bob").slice(0, 16)}.lock`), "1\n");
  const brief2 = ergonBrief(at, "E1-x", "2");
  const before = records(at).length;
  const send = run(at, ["send", brief2, "--to", "bob"]);
  assert.equal(send.code, 1);
  assert.ok(send.err.includes("another route command holds"));
  assert.equal(records(at).length, before);
});

test("accept succeeds when the count cannot be kept", () => {
  const at = project();
  at.hc.set({ t1: { ...terminal("t1", { app: "claude-code", state: "idle" }), turn: 5 } });
  enroll(at, "bob", "claude", ["--terminal", "t1"]);
  assert.equal(send(at).code, 0);
  writeReport(at);
  const identifier = record(at).id;
  fs.writeFileSync(path.join(stateDir(at), "care"), "");
  const done = run(at, ["accept", identifier]);
  assert.equal(done.code, 0);
  assert.ok(done.out.startsWith(`accepted ${identifier}; nothing is committed\n`));
  assert.ok(
    done.out.includes(`the terminal's turn count was not kept: ${path.join(stateDir(at), "care", "bob.json")}`),
  );
});

test("a harness named like a member is handed blank", () => {
  const at = project();
  enroll(at, "ctor", "constructor", ["--inbox"]);
  const done = run(at, ["compact", "ctor"]);
  assert.equal(done.code, 3);
  assert.ok(done.out.includes("no probed command"));
});

test("a kept turn spelled as a float counts", () => {
  const at = project();
  terminalPeer(at);
  fs.writeFileSync(careFile(at), '{"turn": 5.0, "cleared_at": ""}\n');
  settled(at);
  const done = run(at, ["compact", "bob"], {
    adapters: {
      wrapper: () => {
        compactRecord(at, 12_000);
        return new Attempt("wrapper", Result.SENT, "typed");
      },
    },
  });
  assert.equal(done.code, 0);
});

test("a cleared_at outside the stamp form is broken", () => {
  for (const cleared of [
    "2026-02-01",
    "2026-02-01T00:00:00",
    "Sun, 01 Feb 2026 00:00:00 GMT",
    "x 1",
    "2026",
    "2026-02-30T00:00:00+00:00",
  ]) {
    const at = project();
    terminalPeer(at);
    fs.writeFileSync(careFile(at), JSON.stringify({ turn: 5, cleared_at: cleared }));
    const done = run(at, ["care", "bob"]);
    assert.equal(done.code, 1, cleared);
    assert.ok(done.err.includes("not a usable record"), cleared);
  }
});

test("a deep care file is broken", () => {
  const at = project();
  terminalPeer(at);
  fs.writeFileSync(careFile(at), "[".repeat(20000));
  const done = run(at, ["care", "bob"]);
  assert.equal(done.code, 1);
  assert.ok(done.err.includes("not a usable record"));
});

test("a count past the double bound is no count", () => {
  const at = project();
  terminalPeer(at);
  at.hc.set({ t1: { ...terminal("t1", { app: "claude-code", state: "idle" }), turn: 9007199254740992 } });
  settled(at);
  const done = run(at, ["compact", "bob"]);
  assert.equal(done.code, 1);
  assert.ok(done.err.includes("turn count is none, kept 5"));
});

// Round 3: the three lock-order defects of the second remarks

test("an assignment written while the act takes the lock is seen", () => {
  const at = project();
  terminalPeer(at);
  settled(at);
  const realMkdir = fs.mkdirSync;
  let fired = false;
  fs.mkdirSync = (/** @type {any} */ target, /** @type {any} */ options) => {
    if (!fired && String(target).endsWith("locks")) {
      fired = true;
      const row = { ...record(at), id: "call-aaaaaaaaaa", closed: "" };
      fs.writeFileSync(path.join(stateDir(at), "assignments", "call-aaaaaaaaaa.json"), JSON.stringify(row));
    }
    return realMkdir(target, options);
  };
  try {
    const done = run(at, ["compact", "bob"]);
    assert.equal(done.code, 1);
    assert.ok(done.err.includes("is open"));
    assert.deepEqual(at.hc.calls("send"), []);
  } finally {
    fs.mkdirSync = realMkdir;
  }
});

test("accept under a held lock leaves no row", () => {
  const at = project();
  at.hc.set({ t1: { ...terminal("t1", { app: "claude-code", state: "idle" }), turn: 5 } });
  enroll(at, "bob", "claude", ["--terminal", "t1"]);
  assert.equal(send(at).code, 0);
  writeReport(at);
  const identifier = record(at).id;
  const locks = path.join(stateDir(at), "locks");
  fs.mkdirSync(locks, { recursive: true });
  const lock = path.join(locks, `${sha256Hex("bob").slice(0, 16)}.lock`);
  fs.writeFileSync(lock, "1\n");
  const first = run(at, ["accept", identifier]);
  assert.equal(first.code, 1);
  assert.ok(first.err.includes("another route command holds"));
  const evaluations = path.join(at.root, "_aitna", ".local", "dispatch-evaluations.jsonl");
  assert.equal(fs.existsSync(evaluations), false);
  assert.equal(record(at).closed, "");
  assert.equal(fs.existsSync(careFile(at)), false);
  fs.unlinkSync(lock);
  assert.equal(run(at, ["accept", identifier]).code, 0);
  assert.equal(fs.readFileSync(evaluations, "utf8").trim().split("\n").length, 1);
  assert.equal(record(at).closed, "accepted");
  assert.equal(JSON.parse(fs.readFileSync(careFile(at), "utf8")).turn, 5);
});

test("return under a held lock leaves no remarks", () => {
  const at = project();
  enroll(at, "bob", "claude", ["--terminal", "t1"]);
  assert.equal(send(at).code, 0);
  writeReport(at);
  const identifier = record(at).id;
  const remarks = path.join(at.root, "m.md");
  fs.writeFileSync(remarks, "1. fix");
  const locks = path.join(stateDir(at), "locks");
  fs.mkdirSync(locks, { recursive: true });
  const lock = path.join(locks, `${sha256Hex("bob").slice(0, 16)}.lock`);
  fs.writeFileSync(lock, "1\n");
  const first = run(at, ["return", identifier, "--remarks", remarks]);
  assert.equal(first.code, 1);
  assert.ok(first.err.includes("another route command holds"));
  assert.deepEqual(
    fs.readdirSync(path.join(at.root, "job")).filter((name) => name.includes("-remarks-")),
    [],
  );
  assert.equal(record(at).incarnation, 1);
  assert.equal(record(at).closed, "");
  fs.unlinkSync(lock);
  assert.equal(run(at, ["return", identifier, "--remarks", remarks]).code, 0);
  assert.equal(fs.readdirSync(path.join(at.root, "job")).filter((name) => name.includes("-remarks-")).length, 1);
  assert.equal(record(at).incarnation, 2);
});
