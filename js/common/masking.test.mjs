/**
 * node:test for `js/common/masking.mjs`, the twin of `meta/tests/test_masking.py`: the rows of each
 * kind, positive and negative, are the table both implementations read.
 */

import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

import { embeddedTreeRoot } from "../akmon/_tree.mjs";
import { mask } from "./masking.mjs";
import { tempDir } from "./temp_dir.test.mjs";
import { parse } from "../vendor/smol-toml/dist/index.js";

test("mask: the shared table", () => {
  const file = path.join(embeddedTreeRoot(), "meta", "conformance", "units", "masking.toml");
  const table = /** @type {any} */ (parse(fs.readFileSync(file, "utf8")));
  assert.ok(table.case.length > 0);
  for (const row of table.case) {
    const [text, environ] = JSON.parse(row.args_json);
    assert.deepEqual(mask(text, environ), JSON.parse(row.expected_json), row.id);
  }
});

test("mask: an existing path is not a secret, the same value of a missing file is", () => {
  const dir = tempDir("masking-test-");
  const present = path.join(dir, "key-file");
  fs.writeFileSync(present, "x");
  const missing = path.join(dir, "no-such-file");

  const result = mask(`${present} ${missing}`, { A_KEY: present, B_KEY: missing });

  assert.deepEqual(result, [`${present} ***`, 1]);
});
