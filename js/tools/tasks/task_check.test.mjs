/**
 * node:test for `js/tools/tasks/task_check.mjs` — the twin of `meta/tests/test_task_check.py`.
 */

import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

import { tempDir } from "../../common/temp_dir.test.mjs";
import { check, ContractError, contractTexts } from "./task_check.mjs";
import { parseSections } from "./task_model.mjs";

const TEXTS = contractTexts();

/** @type {Record<string, string>} */
const TASK_SECTIONS = {
  Goal: "Build the tool.",
  Scope: "Owns tools/x.py.",
  "Done when": "- `uv run pytest -q → exit 0`",
};

/**
 * @param {Record<string, string>} body
 * @returns {import("./task_model.mjs").Section[]}
 */
function toSections(body) {
  const document = `# Doc\n\n${Object.entries(body)
    .map(([name, text]) => `## ${name}\n\n${text}`)
    .join("\n\n")}\n`;
  return parseSections(document);
}

/**
 * @param {Record<string, string>} body
 * @param {string} mode
 * @param {string} root
 * @returns {string[]}
 */
function problems(body, mode, root) {
  try {
    check(toSections(body), mode, { root, spec: null }, TEXTS);
  } catch (exc) {
    assert.ok(exc instanceof ContractError);
    return exc.problems;
  }
  return assert.fail("the description was not refused");
}

/**
 * @returns {string}
 */
function root() {
  const dir = tempDir("task-check-test-");
  fs.mkdirSync(path.join(dir, "docs", "adr"), { recursive: true });
  fs.writeFileSync(path.join(dir, "docs", "adr", "a.md"), "adr\n");
  return dir;
}

test("test_scope_paths_only_in_brief_mode", () => {
  const dir = root();
  const withScope = { ...TASK_SECTIONS, Scope: "Owns tools/x.py. See /tmp/x and ~/y." };
  assert.deepEqual(check(toSections(withScope), "task", { root: dir, spec: null }, TEXTS), []);
  const portable = problems(withScope, "portable", dir);
  assert.equal(portable.length, 2);
  assert.ok(portable.every((problem) => problem.includes("another reader cannot open")));
  const brief = problems(withScope, "brief", dir);
  assert.ok(brief.some((problem) => problem.startsWith("Scope names /tmp/x,")));
  assert.ok(brief.some((problem) => problem.startsWith("Scope names ~/y,")));
});
