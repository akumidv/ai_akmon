/**
 * node:test for `js/tools/tasks/` — the twin of `meta/tests/test_task_model.py`, `test_task_check.py`,
 * `test_task_local.py`, `test_task_github.py` and `test_task_ready.py`, one test per scenario of the
 * specification's R1 to R5, under the same names. The GitHub responses are the recorded
 * `meta/tests/fixtures/task/github_issue_134.json`: no network, no token.
 */

import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { tempDir } from "../../common/temp_dir.test.mjs";
import { parseSpec } from "../spec.mjs";
import { briefTexts, checkBrief, BriefError } from "../park/brief.mjs";
import { check, ContractError, contractTexts } from "./task_check.mjs";
import * as githubAdapter from "./task_github.mjs";
import * as localAdapter from "./task_local.mjs";
import { TaskError, makeTask, parseId, parseSections, taskTexts } from "./task_model.mjs";
import { assess, makeReadiness } from "./task_ready.mjs";
import { Registry, locate, makeResource, resourceOf, resourcesOf } from "./task_registry.mjs";
import { main as taskMain } from "../task.mjs";

const TEXTS = taskTexts();
const CONTRACT = contractTexts();
const HERE = path.dirname(fileURLToPath(import.meta.url));
const ISSUE = JSON.parse(
  fs.readFileSync(
    path.join(HERE, "..", "..", "..", "meta", "tests", "fixtures", "task", "github_issue_134.json"),
    "utf8",
  ),
);
const GITHUB = { kind: "github", url: "https://github.com/example-owner/example-repo", token_env: "GITHUB_TOKEN" };

/** @returns {Registry} */
function registry() {
  const known = new Registry();
  known.register("local", localAdapter.createAdapter);
  known.register("github", githubAdapter.createAdapter);
  return known;
}

/**
 * @param {string} text
 * @param {Record<string, unknown>} record
 * @param {string} root
 * @param {Record<string, string>} [environment]
 */
function locateTask(text, record, root, environment = {}) {
  return locate(parseId(text, TEXTS), resourcesOf(record, TEXTS), registry(), { root, environment, texts: TEXTS });
}

// ---- R1: a task id names its resource, and the resource is declared ----------------------------------

test("test_id_parses", () => {
  assert.deepEqual(parseId("local:A94", TEXTS), { resource: "local", key: "A94" });
  assert.deepEqual(parseId("github:134", TEXTS), { resource: "github", key: "134" });
  for (const bad of ["A94", ":A94", "local:", "local: A94", "github 134"]) {
    assert.throws(
      () => parseId(bad, TEXTS),
      (exc) => exc instanceof TaskError && exc.message.includes("<resource>:<key>"),
    );
  }
});

test("test_undeclared_resource", async () => {
  const dir = tempDir("task-model-");
  await assert.rejects(locateTask("jira:X-1", {}, dir), /\[trackers\.jira\]/u);
  await assert.rejects(locateTask("jira:X-1", { trackers: { github: GITHUB } }, dir), /\[trackers\.jira\]/u);
});

test("test_missing_token", async () => {
  const dir = tempDir("task-model-");
  const record = { trackers: { github: GITHUB } };
  await assert.rejects(locateTask("github:134", record, dir, {}), (exc) => {
    assert.ok(exc instanceof TaskError);
    assert.match(exc.message, /GITHUB_TOKEN/u);
    assert.ok(!exc.message.includes("\n"));
    return true;
  });
  const adapter = await locateTask("github:134", record, dir, { GITHUB_TOKEN: "recorded-fixture-token" });
  assert.equal(adapter.mode, "portable");
  const { token_env: _omitted, ...withoutToken } = GITHUB;
  await assert.rejects(locateTask("github:134", { trackers: { github: withoutToken } }, dir), /token_env/u);
});

test("test_local_implicit", async () => {
  const dir = tempDir("task-model-");
  const resource = resourceOf(parseId("local:A94", TEXTS), new Map(), TEXTS);
  assert.deepEqual([resource.name, resource.kind], ["local", "local"]);
  assert.equal((await locateTask("local:A94", {}, dir)).mode, "task");
});

test("test_outside_adapter", async () => {
  const dir = tempDir("task-model-");
  fs.writeFileSync(
    path.join(dir, "outside_tracker_adapter.mjs"),
    [
      "export function create_adapter() {",
      "  return { mode: 'task', read: async (key) => ({ id: `acme:${key}`, title: 'from outside', status: 'active' }) };",
      "}",
      "",
    ].join("\n"),
  );
  const record = {
    trackers: { acme: { kind: "acme", adapter: "./outside_tracker_adapter.mjs", url: "https://acme.example" } },
  };
  const task = await (await locateTask("acme:7", record, dir)).read("7");
  assert.deepEqual([task.id, task.title], ["acme:7", "from outside"]);
});

test("test_unknown_kind", async () => {
  const dir = tempDir("task-model-");
  const record = { trackers: { lab: { kind: "gitlab", url: "https://gitlab.example/g/p" } } };
  await assert.rejects(locateTask("lab:1", record, dir), (exc) => {
    assert.ok(exc instanceof TaskError);
    assert.match(exc.message, /gitlab/u);
    assert.match(exc.message, /github, local/u);
    assert.ok(exc.message.includes('adapter = "pkg.module"'));
    return true;
  });
  const unreachable = { trackers: { lab: { kind: "gitlab", adapter: "no_such_adapter_module_anywhere" } } };
  await assert.rejects(locateTask("lab:1", unreachable, dir), /cannot be imported/u);
});

// ---- R2: one contract check, three modes ---------------------------------------------------------------

const BRIEF_SECTIONS = {
  Goal: "Build the tool.",
  Sources: "- `docs/design/d.md@abc1234` — design\n- docs/adr/a.md § D14 — accepted",
  Scope: "Checkpoint: meta/.ergon/A1-x/sessions/s1.md\nOwns tools/x.py.",
  "Out of scope": "The hook.",
  "Working shape": "H: it is fast · bar: 1s",
  Decided: "- D-A a → ADR 1/D1",
  Open: "- D-X: which format — the owner — keep the old one until answered",
  Do: "1. Write it.\n2. Test it.",
  "Done when": "- R1.1, R1.2\n- `uv run pytest -q → exit 0`",
  Report: "As the report contract.",
};
/** @type {Record<string, string>} */
const TASK_SECTIONS = {
  Goal: "Build the tool.",
  Scope: "Owns tools/x.py.",
  "Done when": "- `uv run pytest -q → exit 0`",
};
const SPEC_TEXT =
  "# Spec\n\n> **Stage: accepted.**\n\n### R1-rule-1 — the thing · ADDED · A1.1\n\n- **R1.1 — it works.** Test: `unit t.py::test_a`.\n";

/** @returns {string} */
function checkRoot() {
  const dir = tempDir("task-check-");
  fs.mkdirSync(path.join(dir, "docs", "adr"), { recursive: true });
  fs.mkdirSync(path.join(dir, "docs", "design"), { recursive: true });
  fs.writeFileSync(path.join(dir, "docs", "adr", "a.md"), "adr\n");
  fs.writeFileSync(path.join(dir, "docs", "design", "d.md"), "design\n");
  return dir;
}

/**
 * @param {Record<string, string>} sections
 * @returns {string}
 */
function document(sections) {
  return `# Doc\n\n${Object.entries(sections)
    .map(([name, body]) => `## ${name}\n\n${body}`)
    .join("\n\n")}\n`;
}

/**
 * The task sections with the named ones added, in the contract's order.
 * @param {Record<string, string>} extra
 * @returns {Record<string, string>}
 */
function taskWith(extra) {
  const merged = { ...TASK_SECTIONS, ...extra };
  return Object.fromEntries(
    CONTRACT.contract_sections.filter((name) => name in merged).map((name) => [name, merged[name]]),
  );
}

/**
 * @param {Record<string, string>} sections
 * @param {string} mode
 * @param {string} root
 * @param {import("../spec.mjs").Spec | null} [spec]
 * @returns {string[]}
 */
function problemsOf(sections, mode, root, spec = null) {
  try {
    check(parseSections(document(sections)), mode, { root, spec }, CONTRACT);
  } catch (exc) {
    assert.ok(exc instanceof ContractError);
    return exc.problems;
  }
  return assert.fail("the description was not refused");
}

/**
 * @param {Record<string, string>} sections
 * @param {string} mode
 * @param {string} root
 * @param {import("../spec.mjs").Spec | null} [spec]
 * @returns {string[]}
 */
function passes(sections, mode, root, spec = null) {
  return check(parseSections(document(sections)), mode, { root, spec }, CONTRACT);
}

test("test_task_mode_required", () => {
  const root = checkRoot();
  assert.deepEqual(passes(TASK_SECTIONS, "task", root), []);
  for (const name of Object.keys(TASK_SECTIONS)) {
    const without = Object.fromEntries(Object.entries(TASK_SECTIONS).filter(([key]) => key !== name));
    const problems = problemsOf(without, "task", root);
    assert.equal(problems.length, 1);
    assert.ok(problems[0].includes(name));
  }
});

test("test_brief_mode_parity", () => {
  const root = checkRoot();
  const texts = briefTexts();
  /**
   * @param {string} text
   * @returns {string[]}
   */
  function briefProblems(text) {
    try {
      checkBrief(text, root, texts);
    } catch (exc) {
      assert.ok(exc instanceof BriefError);
      return exc.problems;
    }
    return assert.fail("the brief was not refused");
  }
  const variants = {
    "no goal": Object.fromEntries(Object.entries(BRIEF_SECTIONS).filter(([key]) => key !== "Goal")),
    "no checkpoint": { ...BRIEF_SECTIONS, Scope: "Owns tools/x.py." },
    "unnumbered do": { ...BRIEF_SECTIONS, Do: "Write it." },
    "open without default": { ...BRIEF_SECTIONS, Open: "- D-X: which format — the owner" },
    "source without status": { ...BRIEF_SECTIONS, Sources: "- docs/adr/a.md § D14" },
    "source missing": { ...BRIEF_SECTIONS, Sources: "- docs/adr/gone.md — accepted" },
    "gate without result": { ...BRIEF_SECTIONS, "Done when": "- `uv run pytest`" },
  };
  for (const [name, sections] of Object.entries(variants)) {
    assert.deepEqual(briefProblems(document(sections)), problemsOf(sections, "brief", root), name);
  }
  assert.deepEqual(passes(BRIEF_SECTIONS, "brief", root), []);
  assert.ok(
    problemsOf({ ...BRIEF_SECTIONS, Scope: "Owns tools/x.py." }, "brief", root).some((p) => p.includes("checkpoint")),
  );
  assert.deepEqual(passes(TASK_SECTIONS, "task", root), []);
});

test("test_portable_local_reference", () => {
  const root = checkRoot();
  const plan = path.join(root, "meta", ".ergon", "A94-task-model", "PLAN.md");
  fs.mkdirSync(path.dirname(plan), { recursive: true });
  fs.writeFileSync(plan, "plan\n");
  const sections = taskWith({ Sources: "- `meta/.ergon/A94-task-model/PLAN.md` — read" });
  assert.deepEqual(passes(sections, "task", root), []);
  const problems = problemsOf(sections, "portable", root);
  assert.equal(problems.length, 1);
  assert.ok(problems[0].includes("meta/.ergon/A94-task-model/PLAN.md"));
  const absolute = { ...TASK_SECTIONS, Scope: "See /home/dev/notes.md and the checkpoint sessions/s1-checkpoint.md" };
  assert.equal(problemsOf(absolute, "portable", root).length, 2);
  const reachable = taskWith({ Sources: "- https://example.invalid/pull/1 — read\n- docs/adr/a.md@abc1234 — design" });
  assert.deepEqual(passes(reachable, "portable", root), []);
});

test("test_done_when_ids_resolve", () => {
  const root = checkRoot();
  const spec = parseSpec("docs/design/x.spec.md", SPEC_TEXT);
  const sections = { ...TASK_SECTIONS, "Done when": "- R9.1\n- `uv run pytest -q → exit 0`" };
  const problems = problemsOf(sections, "task", root, spec);
  assert.equal(problems.length, 1);
  assert.ok(problems[0].includes("R9.1"));
  assert.ok(problems[0].includes("docs/design/x.spec.md"));
  const held = { ...TASK_SECTIONS, "Done when": "- R1, R1.1\n- `uv run pytest -q → exit 0`" };
  assert.deepEqual(passes(held, "task", root, spec), []);
  assert.equal(problemsOf({ ...TASK_SECTIONS, "Done when": "- R1.2" }, "task", root, spec).length, 1);
  assert.equal(problemsOf({ ...TASK_SECTIONS, "Done when": "- R2" }, "task", root, spec).length, 1);
});

test("test_open_needs_default", () => {
  const root = checkRoot();
  const first = problemsOf(taskWith({ Open: "- D-X: which format — the owner" }), "task", root)[0];
  assert.ok(first.includes("D-X"));
  assert.ok(first.includes("what the stage does until it is answered"));
  assert.ok(
    problemsOf(taskWith({ Open: "- D-Z: which format" }), "task", root)[0].includes("who answers and the default"),
  );
  assert.ok(problemsOf(taskWith({ Open: "- which format" }), "task", root)[0].includes("not 'D-<code>"));
  const done = taskWith({ Open: "- D-X: which format — the owner — keep the old one until answered" });
  assert.deepEqual(passes(done, "task", root), []);
});

test("test_order_and_unknown", () => {
  const root = checkRoot();
  const reordered = { Scope: TASK_SECTIONS.Scope, Goal: TASK_SECTIONS.Goal, "Done when": TASK_SECTIONS["Done when"] };
  assert.ok(problemsOf(reordered, "task", root)[0].includes("not in the contract's order"));
  const unknown = passes({ ...TASK_SECTIONS, Notes: "Anything.", Appendix: "More." }, "task", root);
  assert.deepEqual(unknown, ["Notes", "Appendix"]);
  assert.throws(() => passes(TASK_SECTIONS, "wrong", root), /mode wrong/u);
});

// ---- R3: the local adapter reads a backlog task --------------------------------------------------------

const BACKLOG = `# Backlog

- A1 · the plain task · active · build the plain thing
- A2[#7] · the described task · blocked (after A1) · build the described thing · [detail](tasks/A2-described.md)
- A3 · the linked-away task · deferred · a goal · [design](https://example.invalid/design)
`;
const DETAIL = `Spec: docs/design/x.spec.md

## Goal

Build the described thing, measured by its test.

## Scope

Owns tools/described.py.

## Done when

- R1.1
`;

/** @returns {string} */
function localRoot() {
  const root = tempDir("task-local-");
  fs.mkdirSync(path.join(root, "_aitna", "tasks"), { recursive: true });
  fs.writeFileSync(path.join(root, "_aitna", "TASKS.md"), BACKLOG);
  fs.writeFileSync(path.join(root, "_aitna", "tasks", "A2-described.md"), DETAIL);
  return root;
}

/**
 * @param {string} root
 * @param {string} key
 */
function readLocal(root, key) {
  const context = { root, environment: {}, texts: TEXTS };
  return localAdapter.createAdapter(makeResource({ name: "local", kind: "local" }), context).read(key);
}

test("test_row_read", async () => {
  const root = localRoot();
  const task = await readLocal(root, "A1");
  assert.equal(task.id, "local:A1");
  assert.equal(task.title, "the plain task");
  assert.equal(task.status, "active");
  assert.deepEqual(task.description, [{ name: "Goal", lines: ["build the plain thing"] }]);
  assert.deepEqual([task.spec, task.scale, task.events, task.decisions], ["", "", [], []]);
  assert.equal((await readLocal(root, "A2")).status, "blocked");
  assert.deepEqual((await readLocal(root, "A3")).description[0].lines, ["a goal"]);
});

test("test_detail_sections", async () => {
  const root = localRoot();
  const task = await readLocal(root, "A2");
  assert.deepEqual(
    task.description.map((section) => section.name),
    ["Goal", "Scope", "Done when"],
  );
  assert.deepEqual(task.description[0].lines, ["Build the described thing, measured by its test."]);
  assert.equal(task.spec, "docs/design/x.spec.md");
  const plan = path.join(root, "_aitna", ".ergon", "A1-plain");
  fs.mkdirSync(plan, { recursive: true });
  fs.writeFileSync(
    path.join(plan, "PLAN.md"),
    "---\nid: A1\nname: plain\nspec: docs/design/y.spec.md\nscale: small\n---\n# Plan\n",
  );
  const planned = await readLocal(root, "A1");
  assert.deepEqual([planned.spec, planned.scale], ["docs/design/y.spec.md", "small"]);
});

test("test_unknown_id", async () => {
  const root = localRoot();
  await assert.rejects(readLocal(root, "A99"), (exc) => {
    assert.ok(exc instanceof TaskError);
    assert.ok(exc.message.includes("local:A99"));
    assert.ok(exc.message.includes("_aitna/TASKS.md"));
    return true;
  });
  fs.unlinkSync(path.join(root, "_aitna", "TASKS.md"));
  await assert.rejects(readLocal(root, "A1"), /_aitna\/TASKS\.md/u);
});

// ---- R4: the GitHub adapter reads an issue --------------------------------------------------------------

const RESOURCE = makeResource({
  name: "github",
  kind: "github",
  url: "https://github.com/example-owner/example-repo",
  token_env: "GITHUB_TOKEN",
  options: { blocked_label: "blocked", deferred_label: "on hold" },
});

/**
 * A fetch that answers from a recorded response and remembers what it was asked.
 * @param {unknown} answer
 * @returns {{calls: [string, Record<string, string>][], fetch: githubAdapter.GithubAdapter["_fetch"]}}
 */
function recorded(answer) {
  /** @type {[string, Record<string, string>][]} */
  const calls = [];
  return {
    calls,
    fetch: async (url, headers) => {
      calls.push([url, { ...headers }]);
      if (answer instanceof Error) {
        throw answer;
      }
      return answer;
    },
  };
}

/**
 * @param {{fetch: githubAdapter.GithubAdapter["_fetch"]}} fetcher
 * @param {import("./task_registry.mjs").Resource} [resource]
 * @returns {githubAdapter.GithubAdapter}
 */
function adapterOf(fetcher, resource = RESOURCE) {
  return new githubAdapter.GithubAdapter(
    githubAdapter.repositoryOf(resource, TEXTS),
    "recorded-fixture-token",
    fetcher.fetch,
    TEXTS,
  );
}

/**
 * @param {string} state
 * @param {...string} labels
 */
function issueWith(state, ...labels) {
  return { ...structuredClone(ISSUE), state, labels: labels.map((name) => ({ name })) };
}

test("test_issue_read", async () => {
  const fetcher = recorded(ISSUE);
  const task = await adapterOf(fetcher).read("134");
  assert.equal(fetcher.calls[0][0], "https://api.github.com/repos/example-owner/example-repo/issues/134");
  assert.equal(fetcher.calls[0][1].Authorization, "Bearer recorded-fixture-token");
  assert.equal(task.id, "github:134");
  assert.equal(task.title, "Reject a description with no Done when");
  assert.equal(task.status, "active");
  assert.deepEqual(
    task.description.map((section) => section.name),
    ["Goal", "Scope", "Done when"],
  );
  assert.deepEqual(task.description[2].lines, ["- R2.1", "- `uv run pytest -q → exit 0`"]);
  assert.deepEqual([task.spec, task.scale], ["docs/design/task-model.spec.md", "medium"]);
});

test("test_status_map", async () => {
  /**
   * @param {string} state
   * @param {...string} labels
   * @returns {Promise<string>}
   */
  const status = async (state, ...labels) =>
    (await adapterOf(recorded(issueWith(state, ...labels))).read("134")).status;
  assert.equal(await status("open"), "active");
  assert.equal(await status("closed"), "done");
  assert.equal(await status("open", "task", "blocked"), "blocked");
  assert.equal(await status("open", "on hold"), "deferred");
  assert.equal(await status("closed", "blocked"), "done");
});

test("test_label_names_default_to_blocked_and_deferred", async () => {
  const undeclared = makeResource({ name: "github", kind: "github", url: RESOURCE.url, token_env: RESOURCE.token_env });
  /**
   * @param {import("./task_registry.mjs").Resource} resource
   * @param {...string} labels
   * @returns {Promise<string>}
   */
  const status = async (resource, ...labels) =>
    (await adapterOf(recorded(issueWith("open", ...labels)), resource).read("134")).status;
  assert.equal(await status(undeclared, "blocked"), "blocked");
  assert.equal(await status(undeclared, "deferred"), "deferred");
  assert.equal(await status(undeclared, "on hold"), "active");
  assert.equal(await status(RESOURCE, "deferred"), "active");
  assert.equal(await status(RESOURCE, "on hold"), "deferred");
  assert.equal(await status(RESOURCE, "blocked", "on hold"), "blocked");
});

test("test_failures_are_one_line_each", async () => {
  /**
   * @param {number} status
   * @returns {Promise<string>}
   */
  const refused = async (status) => {
    try {
      await adapterOf(recorded(new githubAdapter.HttpFailure("raw", status))).read("134");
    } catch (exc) {
      assert.ok(exc instanceof TaskError);
      return exc.message;
    }
    return assert.fail("the read was not refused");
  };
  assert.ok((await refused(404)).includes("no issue 134"));
  assert.ok((await refused(401)).includes("GITHUB_TOKEN"));
  assert.ok((await refused(500)).includes("HTTP 500"));
  await assert.rejects(adapterOf(recorded(ISSUE)).read("abc"), /not an issue number/u);
  await assert.rejects(adapterOf(recorded({ message: "Not Found" })).read("134"), /not an issue/u);
  const bad = makeResource({
    name: "github",
    kind: "github",
    url: "https://github.com/only-owner",
    token_env: "GITHUB_TOKEN",
  });
  assert.throws(() => githubAdapter.repositoryOf(bad, TEXTS), /<owner>\/<repository>/u);
});

test("test_enterprise_host_reads_its_own_api", () => {
  const resource = makeResource({
    name: "gh",
    kind: "github",
    url: "https://git.example.invalid/team/app.git",
    token_env: "T",
  });
  assert.equal(githubAdapter.repositoryOf(resource, TEXTS).api, "https://git.example.invalid/api/v3/repos/team/app");
});

// ---- R5: a ready task passes the mechanical half before any model is asked ----------------------------------

const GOOD = [
  { name: "Goal", lines: ["Build it."] },
  { name: "Scope", lines: ["Owns tools/x.py."] },
  { name: "Done when", lines: ["- `uv run pytest -q → exit 0`"] },
];

test("test_mechanical_first", () => {
  const context = { root: tempDir("task-ready-"), spec: null };
  /** @type {import("./task_model.mjs").Task[]} */
  const calls = [];
  /** @param {import("./task_model.mjs").Task} task */
  const judge = (task) => {
    calls.push(task);
    return makeReadiness({ ready: true, judged: true });
  };
  const failing = makeTask({ id: "local:A1", title: "t", status: "active", description: GOOD.slice(0, 2) });
  const verdict = assess(failing, "task", context, CONTRACT, judge);
  assert.equal(verdict.ready, false);
  assert.ok(verdict.problems[0].includes("Done when"));
  assert.deepEqual(calls, []);
  const passing = makeTask({ id: "local:A1", title: "t", status: "active", description: GOOD });
  assert.equal(assess(passing, "task", context, CONTRACT, judge).judged, true);
  assert.deepEqual(calls, [passing]);
  assert.deepEqual(assess(passing, "task", context, CONTRACT), makeReadiness({ ready: true }));
});

test("test_ready_verb_reports_not_ready", async () => {
  const root = tempDir("task-verb-");
  fs.mkdirSync(path.join(root, "_aitna"));
  fs.writeFileSync(path.join(root, "_aitna", "TASKS.md"), "- A1 · bare task · active · only a goal\n");
  /**
   * @param {string[]} argv
   * @returns {Promise<{code: number, out: string, err: string}>}
   */
  async function run(argv) {
    let out = "";
    let err = "";
    const stdout = process.stdout.write;
    const stderr = process.stderr.write;
    process.stdout.write = /** @type {typeof process.stdout.write} */ ((chunk) => ((out += String(chunk)), true));
    process.stderr.write = /** @type {typeof process.stderr.write} */ ((chunk) => ((err += String(chunk)), true));
    try {
      return { code: await taskMain(argv), out, err };
    } finally {
      process.stdout.write = stdout;
      process.stderr.write = stderr;
    }
  }
  const ready = await run(["ready", "local:A1", "--root", root]);
  assert.equal(ready.code, 1);
  assert.ok(ready.err.includes("not ready"));
  assert.ok(ready.err.includes("Scope"));
  assert.equal(ready.out, "");
  const checked = await run(["check", "local:A1", "--root", root]);
  assert.equal(checked.code, 1);
  assert.ok(checked.err.includes("section Scope is missing"));
  const undeclared = await run(["check", "jira:X-1", "--root", root]);
  assert.equal(undeclared.code, 1);
  assert.ok(undeclared.err.includes("[trackers.jira]"));
});
