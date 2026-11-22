/**
 * node:test for `js/tools/model_routing/launch.mjs` — the launch layer (ADR 0034/D09), the twin of
 * `meta/tests/test_launch.py`. No test starts a real carrier: the runner tests start `/bin/sh`.
 */

import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

import { tempDir } from "../../common/temp_dir.test.mjs";
import { main as dispatchMain } from "./dispatch.mjs";
import { Completed, LaunchStartError, run } from "./launch.mjs";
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
