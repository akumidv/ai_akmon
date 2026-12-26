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
import { acquireLease, parkTexts, readLease } from "../park/park.mjs";
import { Attempt, Result } from "./delivery.mjs";
import { CallRequest, CallResult, Site, evaluationsPath, leaseContext, readEvaluations } from "./launch.mjs";
import { launchTarget, loadRegistry } from "./routing.mjs";
import { main, routeHeadless, styleOf } from "./route.mjs";
import { Project, REPORT_BODY, terminal } from "./routekit.test.mjs";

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
 * @param {{ack?: string, body?: string, ready?: boolean}} [report]
 * @returns {string}
 */
function writeReport(at, { ack, body = REPORT_BODY, ready = true } = {}) {
  const found = record(at);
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
  const argv = ["send", brief, "--to", "bob", "--writes", "--worktree", worktree];
  const refused = run(at, argv, { root: worktree });
  assert.equal(refused.code, 1);
  assert.match(refused.err, /no live lease/);
  const assignments = path.join(root, "_aitna", ".local", "route", "assignments");
  assert.equal(fs.existsSync(assignments), false);
  assert.equal(run(at, ["send", brief, "--to", "bob", "--writes"], { root: worktree }).code, 1);
  const holder = { harness: "", sessionId: "", machine: os.hostname(), worktree };
  acquireLease(athlos, holder, parkTexts(), leaseContext(Date.now() / 1000));
  assert.equal(run(at, argv, { root: worktree }).code, 0);
  // The records of a linked worktree are the main checkout's.
  assert.ok(fs.readdirSync(assignments).length > 0);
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
