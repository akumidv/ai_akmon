/**
 * node:test for `js/tools/park/checkpoint.mjs` — the twin of `meta/tests/test_checkpoint.py`, one test per
 * scenario of the specification's R1, R2 and R5, under the same names.
 */

import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

import { tempDir } from "../../common/temp_dir.test.mjs";
import {
  CheckpointError,
  checkpointTexts,
  continueCheckpoint,
  main,
  parseCheckpoint,
  readCheckpoint,
  renderCheckpoint,
  writeCheckpoint,
} from "./checkpoint.mjs";
import { ParkError, ergonNames } from "./park.mjs";

const TEXTS = checkpointTexts();
const ERGON_A = "C5-alpha";
const ERGON_B = "C6-beta";

/**
 * @param {string} base
 * @returns {string}
 */
function project(base) {
  const root = path.join(base, "project");
  fs.mkdirSync(path.join(root, "_aitna", ".ergon", ERGON_A), { recursive: true });
  fs.mkdirSync(path.join(root, "_aitna", ".ergon", ERGON_B), { recursive: true });
  fs.writeFileSync(path.join(root, "AGENTS.md"), "# agents\n");
  return root;
}

/**
 * @param {Record<string, string>} [over]
 * @param {Record<string, string>} [extra]
 * @returns {string}
 */
function text(over = {}, extra = {}) {
  const header = {
    session: "s1",
    harness: "claude",
    model: "opus@high",
    role: "engineer",
    style: "delegating",
    actor: "developer",
    unit: "C5.1",
    parent: "—",
    worktree: "—",
    branch: "—",
    base: "abc1234",
    brief: "—",
    report: "—",
    state: "working",
    next: "write the tests",
    ...over,
    ...extra,
  };
  const lines = [
    "---",
    ...Object.entries(header).map(([key, value]) => `${key}: ${value}`),
    "---",
    "",
    "# Checkpoint",
    "",
  ];
  const sections = {
    Goal: ["Build the checkpoint"],
    Decisions: ["- D-X a -> ADR 0034/D14"],
    Open: ["D-Y"],
    Next: ["run the tests"],
    Continue: ["Start from the checkpoint."],
  };
  for (const [name, content] of Object.entries(sections)) {
    lines.push(`## ${name}`, "", ...content, "");
  }
  return lines.join("\n");
}

/**
 * @param {string} root
 * @param {string} body
 * @param {string} [writer]
 * @returns {string}
 */
function put(root, body, writer = "s1") {
  return writeCheckpoint(body, writer, root, TEXTS);
}

/**
 * @param {string} dir
 * @returns {string[]}
 */
function markdownFiles(dir) {
  return fs.readdirSync(dir, { recursive: true, encoding: "utf8" }).filter((name) => name.endsWith(".md"));
}

test("test_written_through_main_checkout", () => {
  const root = project(tempDir("checkpoint-test-"));
  const flags = ["-c", "user.email=t@example.com", "-c", "user.name=t", "-c", "commit.gpgsign=false"];
  const git = (/** @type {string[]} */ ...args) =>
    execFileSync("git", [...flags, ...args], { cwd: root, stdio: "ignore" });
  git("init", "-q");
  git("add", "AGENTS.md");
  git("commit", "-q", "-m", "init");
  const worktree = path.join(root, ".worktrees", "C5-alpha.1");
  git("worktree", "add", "-q", worktree, "-b", "_aitna/C5-alpha.1");
  const written = writeCheckpoint(text(), "s1", worktree, TEXTS);
  assert.equal(written, path.join(root, "_aitna", ".ergon", ERGON_A, "sessions", "s1.md"));
  assert.equal(fs.existsSync(path.join(worktree, "_aitna", ".ergon")), false);
  const [, read] = readCheckpoint(root, "s1", TEXTS);
  assert.equal(read.header.unit, "C5.1");
  assert.equal(read.header.nextAction, "write the tests");
});

test("test_unknown_field_refused", () => {
  const root = project(tempDir("checkpoint-test-"));
  assert.throws(
    () => put(root, text({}, { mood: "fine" })),
    (exc) => exc instanceof ParkError && /mood/u.test(exc.message),
  );
});

test("test_git_facts_and_dates_refused", () => {
  const root = project(tempDir("checkpoint-test-"));
  assert.throws(
    () => put(root, text({}, { changed: "a.py" })),
    (exc) => exc instanceof CheckpointError && /changed/u.test(exc.message),
  );
  assert.throws(() => put(root, text({}, { date: "today" })), /date/u);
  assert.throws(() => put(root, text({}, { saved_at: "x" })), /saved_at/u);
  assert.deepEqual(markdownFiles(path.join(root, "_aitna", ".ergon")), []);
});

test("test_size_cap", () => {
  const root = project(tempDir("checkpoint-test-"));
  const lines = (/** @type {number} */ count) =>
    Array.from({ length: count }, (_, n) => `- D-${n} a -> somewhere`).join("\n");
  const body = text().replace("- D-X a -> ADR 0034/D14", lines(79));
  assert.throws(() => put(root, body), /over the cap of 60.*Decisions \(79\)/u);
  put(root, text().replace("- D-X a -> ADR 0034/D14", lines(55)));
});

test("test_no_unit", () => {
  const root = project(tempDir("checkpoint-test-"));
  const written = put(root, text({ unit: "—" }));
  assert.equal(written, path.join(root, "_aitna", ".ergon", "sessions", "s1.md"));
  assert.match(fs.readFileSync(written, "utf8"), /unit: —/u);
  assert.deepEqual(ergonNames(root), [ERGON_A, ERGON_B]);
});

test("test_move_between_ergons", () => {
  const root = project(tempDir("checkpoint-test-"));
  const old = put(root, text({ unit: "C5.1" }));
  const oldText = "_aitna/.ergon/C5-alpha/sessions/s1.md";
  const fresh = put(root, text({ unit: "C6", parent: oldText }));
  const moved = parseCheckpoint(fs.readFileSync(old, "utf8"), "old", TEXTS);
  assert.equal(moved.header.state, "moved");
  assert.equal(moved.header.nextAction, "_aitna/.ergon/C6-beta/sessions/s1.md");
  const child = parseCheckpoint(fs.readFileSync(fresh, "utf8"), "new", TEXTS);
  assert.equal(child.header.parent, oldText);
  assert.equal(child.header.state, "working");
  assert.equal(readCheckpoint(root, "s1", TEXTS)[1].header.unit, "C6");
});

test("test_one_live_file", () => {
  const root = project(tempDir("checkpoint-test-"));
  put(root, text({ unit: "C5.1" }));
  assert.throws(() => put(root, text({ unit: "C6" })), /already has a live checkpoint/u);
  assert.throws(() => put(root, text({ unit: "—" })), /already has a live checkpoint/u);
  put(root, text({ unit: "C5.2" }));
});

test("test_rows_stay_local", () => {
  const root = project(tempDir("checkpoint-test-"));
  const local = path.join(root, "_aitna", ".local");
  fs.mkdirSync(local);
  fs.writeFileSync(path.join(local, "rows.jsonl"), "{}\n");
  const listing = () => fs.readdirSync(local, { recursive: true, encoding: "utf8" }).sort();
  const before = listing();
  put(root, text({ unit: "—" }));
  assert.deepEqual(listing(), before);
  assert.equal(fs.readFileSync(path.join(local, "rows.jsonl"), "utf8"), "{}\n");
});

test("test_one_writer", () => {
  const root = project(tempDir("checkpoint-test-"));
  assert.throws(() => put(root, text(), "s2"), /session s2 may not write the checkpoint of session s1/u);
  assert.deepEqual(markdownFiles(path.join(root, "_aitna", ".ergon")), []);
});

test("test_continue_links_parent", () => {
  const root = project(tempDir("checkpoint-test-"));
  const parentPath = put(root, text({ session: "a1" }), "a1");
  const header = {
    session: "b2",
    harness: "codex",
    unit: "—",
    state: "working",
    nextAction: "—",
    model: "sol",
    role: "—",
    style: "—",
    actor: "—",
    parent: "—",
    worktree: "—",
    branch: "—",
    base: "—",
    brief: "—",
    report: "—",
  };
  const [written, prompt] = continueCheckpoint("a1", header, root, TEXTS);
  assert.equal(prompt, "Start from the checkpoint.");
  const child = parseCheckpoint(fs.readFileSync(written, "utf8"), "child", TEXTS);
  assert.equal(child.header.parent, "_aitna/.ergon/C5-alpha/sessions/a1.md");
  assert.equal(child.header.unit, "C5.1");
  assert.equal(child.body.goal, "Build the checkpoint");
  assert.equal(parseCheckpoint(fs.readFileSync(parentPath, "utf8"), "p", TEXTS).header.state, "working");
  assert.throws(() => continueCheckpoint("b2", header, root, TEXTS), /own checkpoint/u);
});

test("test_render_is_canonical", () => {
  const root = project(tempDir("checkpoint-test-"));
  const stored = fs.readFileSync(put(root, text()), "utf8");
  assert.equal(renderCheckpoint(parseCheckpoint(stored, "x", TEXTS), TEXTS), stored);
});

test("test_command_line", () => {
  const base = tempDir("checkpoint-test-");
  const root = project(base);
  const source = path.join(base, "in.md");
  fs.writeFileSync(source, text());
  /** @param {string[]} argv */
  const run = (argv) => {
    /** @type {string[]} */
    const out = [];
    /** @type {string[]} */
    const err = [];
    const writeOut = process.stdout.write;
    const writeErr = process.stderr.write;
    process.stdout.write = /** @type {typeof process.stdout.write} */ ((chunk) => (out.push(String(chunk)), true));
    process.stderr.write = /** @type {typeof process.stderr.write} */ ((chunk) => (err.push(String(chunk)), true));
    try {
      return { code: main(argv), stdout: out.join(""), stderr: err.join("") };
    } finally {
      process.stdout.write = writeOut;
      process.stderr.write = writeErr;
    }
  };
  const wrote = run(["write", "--writer", "s1", "--file", source, "--root", root]);
  assert.equal(wrote.code, 0);
  assert.equal(wrote.stdout.trim(), "_aitna/.ergon/C5-alpha/sessions/s1.md");
  const read = run(["read", "s1", "--root", root]);
  assert.equal(read.code, 0);
  assert.match(read.stdout, /session: s1/u);
  const refused = run(["write", "--writer", "s9", "--file", source, "--root", root]);
  assert.equal(refused.code, 1);
  assert.match(refused.stderr, /^error: session s9 may not write/u);
});
