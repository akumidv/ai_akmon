/**
 * node:test for `js/common/model_ref.mjs` — the `carrier:model@effort` target grammar (A85), twin of
 * `meta/tests/test_model_ref.py`.
 */

import { test } from "node:test";
import assert from "node:assert/strict";

import { splitModelEffort, splitOpinionEntry } from "./model_ref.mjs";

test("a model splits at its last at sign into the model and the effort", () => {
  /** @type {Array<[string | null, [string | null, string | null]]>} */
  const rows = [
    [null, [null, null]],
    ["", [null, null]],
    ["sol", ["sol", null]],
    ["sol@high", ["sol", "high"]],
    ["acme/qwen3.8-27b-max", ["acme/qwen3.8-27b-max", null]],
    ["a/b@c@d", ["a/b@c", "d"]],
    ["default@high", ["default", "high"]],
    ["@high", [null, "high"]],
    ["m@", ["m", ""]],
  ];
  for (const [text, expected] of rows) {
    assert.deepEqual(splitModelEffort(text), expected, String(text));
  }
});

test("a ladder entry splits on its FIRST colon only; an empty model is no model", () => {
  assert.deepEqual(splitOpinionEntry("claude"), ["claude", null]);
  assert.deepEqual(splitOpinionEntry("claude:opus"), ["claude", "opus"]);
  assert.deepEqual(splitOpinionEntry("opencode:anthropic/claude-sonnet-4"), ["opencode", "anthropic/claude-sonnet-4"]);
  assert.deepEqual(splitOpinionEntry("opencode:qwen3:8b"), ["opencode", "qwen3:8b"]);
  assert.deepEqual(splitOpinionEntry("claude:"), ["claude", null]);
});

test("the two splits compose into the whole grammar", () => {
  const [carrier, pinned] = splitOpinionEntry("opencode:anthropic/claude-sonnet-4@high");
  assert.equal(carrier, "opencode");
  assert.deepEqual(splitModelEffort(pinned), ["anthropic/claude-sonnet-4", "high"]);
});
