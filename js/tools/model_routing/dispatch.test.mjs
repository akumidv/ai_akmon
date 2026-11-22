/**
 * node:test for `js/tools/model_routing/dispatch.mjs` — the dispatch tool (ADR 0034/D01), the twin
 * of `meta/tests/test_dispatch.py`. Every test runs against a scratch project that carries its own
 * mounted tree, so the shipped declarations and the registry the tests read are the ones the test
 * writes, not the ones the repository happens to hold.
 */

import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

import { tempDir } from "../../common/temp_dir.test.mjs";
import { main } from "./dispatch.mjs";

const REGISTRY = {
  providers: {
    claude: {
      operation: "review",
      model_flag: "--model {model}",
      family: "claude",
      models: ["haiku", "sonnet", "opus"],
    },
    codex: {
      operation: "review",
      model_flag: "--model {model}",
      family: "gpt",
      models: ["luna", "terra", "sol"],
      efforts: { flag: "-c model_reasoning_effort={effort}", levels: ["low", "medium", "high", "xhigh", "max"] },
    },
  },
};

const DISPATCHES = {
  dispatches: [
    {
      id: "review-codex-auditor",
      operation: "review",
      role: "auditor",
      carrier: "codex",
      model: "sol",
      effort: null,
      write: false,
      data_classes: ["public", "internal"],
      recipient_classes: ["local", "team"],
    },
    {
      id: "explore-claude-sonnet",
      operation: "explore-search",
      role: "explorer",
      carrier: "claude",
      model: "sonnet",
      effort: null,
      write: false,
      data_classes: ["public"],
      recipient_classes: ["local"],
    },
  ],
};

/**
 * A scratch project with a mounted tree that carries the given declarations and registry.
 * @param {object} [options]
 * @param {object} [options.dispatches] the shipped declarations of the mount
 * @param {object} [options.registry] the registry of the mount
 * @returns {string} the project root
 */
function scratch({ dispatches = DISPATCHES, registry = REGISTRY } = {}) {
  const base = tempDir("dispatch-test-");
  const root = path.join(base, "proj");
  const routing = path.join(root, "_aitna", "akmon", "tools", "model_routing");
  fs.mkdirSync(routing, { recursive: true });
  fs.writeFileSync(path.join(root, "AGENTS.md"), "# project\n");
  fs.writeFileSync(path.join(routing, "dispatches.json"), JSON.stringify(dispatches));
  fs.writeFileSync(path.join(routing, "registry.json"), JSON.stringify(registry));
  return root;
}

/**
 * Write a declaration file into the project's layers.
 * @param {string} root the project root
 * @param {string} relative the path under the project root
 * @param {object} document the declarations
 */
function declare(root, relative, document) {
  const file = path.join(root, relative);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(document));
}

/**
 * Write a score ledger — one JSON object per line.
 * @param {string} root the project root
 * @param {object[]} rows
 * @returns {string} the ledger's path
 */
function ledger(root, rows) {
  const file = path.join(root, "scores.jsonl");
  fs.writeFileSync(file, rows.map((row) => JSON.stringify(row)).join("\n") + "\n");
  return file;
}

/**
 * Run the tool against the scratch project, with the process streams captured.
 * @param {string} root the project root
 * @param {...string} argv the arguments after the verb
 * @returns {{code: number, stdout: string, stderr: string}}
 */
function run(root, ...argv) {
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
    return { code: main(["--project-root", root, ...argv]), stdout, stderr };
  } finally {
    process.stdout.write = out;
    process.stderr.write = err;
  }
}

test("list prints every declared dispatch, in the order of the declarations", () => {
  const result = run(scratch(), "list");
  assert.equal(result.code, 0);
  assert.equal(result.stderr, "");
  assert.equal(
    result.stdout,
    "review-codex-auditor review auditor codex:sol write=false data=public,internal recipient=local,team\n" +
      "explore-claude-sonnet explore-search explorer claude:sonnet write=false data=public recipient=local\n",
  );
});

test("list --operation prints only the dispatches of that operation", () => {
  const result = run(scratch(), "list", "--operation", "review");
  assert.equal(result.code, 0);
  assert.equal(
    result.stdout,
    "review-codex-auditor review auditor codex:sol write=false data=public,internal recipient=local,team\n",
  );
});

test("select without a mode leaves the operation to the session's own carrier", () => {
  const result = run(scratch(), "select", "--operation", "review");
  assert.equal(result.code, 0);
  assert.equal(result.stdout, "off\n");
  assert.equal(result.stderr, "");
});

test("a named dispatch is selected with its pair", () => {
  const result = run(scratch(), "select", "--operation", "review", "--mode", "named", "--id", "review-codex-auditor");
  assert.equal(result.code, 0);
  assert.equal(result.stdout, "review-codex-auditor codex:sol\n");
  assert.equal(result.stderr, "");
});

test("an unknown dispatch id is refused, naming the dispatches that fit", () => {
  const result = run(scratch(), "select", "--operation", "review", "--mode", "named", "--id", "nope");
  assert.equal(result.code, 1);
  assert.equal(result.stdout, "");
  assert.equal(
    result.stderr,
    "dispatch: no dispatch 'nope'; the dispatches that fit 'review' are: review-codex-auditor\n",
  );
});

test("a dispatch that serves another operation is refused", () => {
  const result = run(scratch(), "select", "--operation", "review", "--mode", "named", "--id", "explore-claude-sonnet");
  assert.equal(result.code, 1);
  assert.equal(result.stdout, "");
  assert.equal(
    result.stderr,
    "dispatch: dispatch 'explore-claude-sonnet' serves the operation 'explore-search', not 'review'\n",
  );
});

test("an explicit pair is answered with the pair, effort and all", () => {
  const result = run(
    scratch(),
    "select",
    "--operation",
    "review",
    "--mode",
    "explicit",
    "--explicit",
    "codex:sol@high",
  );
  assert.equal(result.code, 0);
  assert.equal(result.stdout, "explicit:codex:sol codex:sol@high\n");
  assert.equal(result.stderr, "");
});

test("an explicit effort the carrier does not list is refused like the second opinion refuses it", () => {
  const result = run(
    scratch(),
    "select",
    "--operation",
    "review",
    "--mode",
    "explicit",
    "--explicit",
    "codex:sol@bogus",
  );
  assert.equal(result.code, 2);
  assert.equal(result.stdout, "");
  assert.equal(
    result.stderr,
    "dispatch: provider 'codex' does not accept the effort 'bogus'; its levels are: low, medium, high, xhigh, max\n",
  );
});

test("default pins no model and only the effort is sent", () => {
  const result = run(
    scratch(),
    "select",
    "--operation",
    "review",
    "--mode",
    "explicit",
    "--explicit",
    "codex:default@high",
    "--dry-run",
  );
  assert.equal(result.code, 0);
  assert.equal(result.stderr, "");
  const [selected, command] = result.stdout.trim().split("\n");
  assert.equal(selected, "explicit:codex:default codex:default@high");
  assert.equal(command, "codex exec -c model_reasoning_effort=high");
});

test("a declared target the launch layer refuses makes the entry invalid", () => {
  const root = scratch();
  declare(root, "_aitna/.local/dispatches.json", {
    dispatches: [
      { id: "review-bogus", operation: "review", role: "auditor", carrier: "codex", model: "sol", effort: "bogus" },
    ],
  });
  const listed = run(root, "list");
  assert.equal(listed.code, 0);
  const line = listed.stdout.split("\n").find((text) => text.startsWith("review-bogus"));
  assert.ok(line !== undefined);
  assert.ok(line.startsWith("review-bogus review auditor invalid "));
  assert.ok(line.includes("dispatches.json"));
  assert.ok(line.includes("does not accept the effort 'bogus'"));
  const named = run(root, "select", "--operation", "review", "--mode", "named", "--id", "review-bogus");
  assert.equal(named.code, 1);
  assert.ok(named.stderr.includes("dispatch 'review-bogus' is invalid"));
});

test("auto without a passing score row is a typed no-route", () => {
  const result = run(scratch(), "select", "--operation", "review", "--mode", "auto", "--cases-sha", "deadbeef");
  assert.equal(result.code, 3);
  assert.equal(result.stdout, "no-route: no passing score row for codex:sol on case set deadbeef\n");
  assert.equal(result.stderr, "");
});

test("auto with a passing score row selects that dispatch", () => {
  const root = scratch();
  const scores = ledger(root, [
    { target: "codex", model: "sol", cases_sha: "deadbeef", sufficient: true, failed: [], metrics: { pass_rate: 0.9 } },
  ]);
  const result = run(
    root,
    "select",
    "--operation",
    "review",
    "--mode",
    "auto",
    "--cases-sha",
    "deadbeef",
    "--scores",
    scores,
  );
  assert.equal(result.code, 0);
  assert.equal(result.stdout, "review-codex-auditor codex:sol\n");
  assert.equal(result.stderr, "");
});

test("a read-only dispatch does not serve a request that may write", () => {
  const result = run(
    scratch(),
    "select",
    "--operation",
    "review",
    "--mode",
    "named",
    "--id",
    "review-codex-auditor",
    "--write",
  );
  assert.equal(result.code, 1);
  assert.equal(result.stdout, "");
  assert.equal(result.stderr, "dispatch: dispatch 'review-codex-auditor' is read-only and the request may write\n");
});

test("a dispatch does not carry a data class it does not declare", () => {
  const result = run(
    scratch(),
    "select",
    "--operation",
    "review",
    "--mode",
    "named",
    "--id",
    "review-codex-auditor",
    "--data-class",
    "secret",
  );
  assert.equal(result.code, 1);
  assert.equal(result.stdout, "");
  assert.equal(
    result.stderr,
    "dispatch: dispatch 'review-codex-auditor' may not carry the data class 'secret' (it may carry public, internal)\n",
  );
});

test("a dispatch does not hand its result to a class it does not declare", () => {
  const result = run(
    scratch(),
    "select",
    "--operation",
    "review",
    "--mode",
    "named",
    "--id",
    "review-codex-auditor",
    "--recipient-class",
    "external",
  );
  assert.equal(result.code, 1);
  assert.equal(result.stdout, "");
  assert.equal(
    result.stderr,
    "dispatch: dispatch 'review-codex-auditor' may not hand its result to 'external' (it may hand to local, team)\n",
  );
});

test("the strongest layer that declares an operation and a role wins", () => {
  const root = scratch();
  declare(root, path.join("_aitna", "model-routing.json"), {
    dispatches: [
      {
        id: "review-local",
        operation: "review",
        role: "auditor",
        carrier: "claude",
        model: "sonnet",
        effort: null,
        write: false,
        data_classes: ["public"],
        recipient_classes: ["local"],
      },
    ],
  });
  declare(root, path.join("_aitna", ".local", "dispatches.json"), {
    dispatches: [
      {
        id: "review-strongest",
        operation: "review",
        role: "auditor",
        carrier: "codex",
        model: "terra",
        effort: "high",
        write: true,
        data_classes: ["public", "secret"],
        recipient_classes: ["local", "team"],
      },
    ],
  });
  const result = run(root, "list");
  assert.equal(result.code, 0);
  assert.equal(
    result.stdout,
    "review-strongest review auditor codex:terra@high write=true data=public,secret recipient=local,team\n" +
      "explore-claude-sonnet explore-search explorer claude:sonnet write=false data=public recipient=local\n",
  );
});

test("a usage error is one line on stderr", () => {
  const root = scratch();
  const unknownVerb = run(root, "choose");
  assert.equal(unknownVerb.code, 2);
  assert.equal(unknownVerb.stdout, "");
  assert.equal(
    unknownVerb.stderr,
    "dispatch.mjs: error: argument verb: invalid choice: 'choose' (choose from list, select)\n",
  );

  const missingOperation = run(root, "select");
  assert.equal(missingOperation.code, 2);
  assert.equal(missingOperation.stderr, "dispatch.mjs: error: the following arguments are required: --operation\n");

  const unknownOption = run(root, "list", "--mode", "auto");
  assert.equal(unknownOption.code, 2);
  assert.equal(unknownOption.stderr, "dispatch.mjs: error: unrecognized arguments: --mode auto\n");
});
