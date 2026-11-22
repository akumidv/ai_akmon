/**
 * node:test for `js/tools/park/brief.mjs` — the twin of `meta/tests/test_brief_report.py`, one test per
 * scenario of the specification's R7, under the same names.
 */

import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

import { tempDir } from "../../common/temp_dir.test.mjs";
import { BriefError, briefTexts, checkBrief, checkReport, main } from "./brief.mjs";

const TEXTS = briefTexts();

/** @type {Record<string, string>} */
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
const REPORT_SECTIONS = {
  "Files changed": "- tools/x.py",
  "Public signatures changed": "none",
  "Tests changed": "- meta/tests/test_x.py",
  "Accept-when": "| id | status | test |\n|---|---|---|\n| R1.1 | green | test_a |",
  Decisions: "none",
  "Out-of-scope findings": "- a defect — route: separate task",
  Gates: "- pytest → exit 0",
  Commit: "abc1234",
  "For the orchestrator": "Done.",
};

/** @returns {string} */
function root() {
  const dir = tempDir("brief-test-");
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
 * @param {Record<string, string>} sections
 * @param {string} name
 * @param {string} body
 * @returns {Record<string, string>}
 */
function withSection(sections, name, body) {
  return { ...sections, [name]: body };
}

/**
 * @param {string} body
 * @param {string} dir
 * @returns {string}
 */
function refusal(body, dir) {
  try {
    checkBrief(body, dir, TEXTS);
  } catch (exc) {
    assert.ok(exc instanceof BriefError);
    return exc.message;
  }
  return assert.fail("the brief was not refused");
}

test("test_brief_sections", () => {
  const dir = root();
  checkBrief(document(BRIEF_SECTIONS), dir, TEXTS);
  for (const name of Object.keys(BRIEF_SECTIONS)) {
    const without = Object.fromEntries(Object.entries(BRIEF_SECTIONS).filter(([key]) => key !== name));
    assert.ok(refusal(document(without), dir).includes(`section ${name} is missing`));
  }
  assert.match(refusal(document(withSection(BRIEF_SECTIONS, "Goal", "")), dir), /section Goal is missing/u);
  const rest = Object.fromEntries(
    Object.entries(BRIEF_SECTIONS).filter(([key]) => key !== "Goal" && key !== "Sources"),
  );
  const reordered = { Sources: BRIEF_SECTIONS.Sources, Goal: BRIEF_SECTIONS.Goal, ...rest };
  assert.match(refusal(document(reordered), dir), /not in the contract's order/u);
  assert.match(refusal(document(withSection(BRIEF_SECTIONS, "Scope", "Owns tools/x.py.")), dir), /no checkpoint path/u);
  assert.match(refusal(document(withSection(BRIEF_SECTIONS, "Do", "Write it.")), dir), /no numbered step/u);
});

test("test_report_sections", () => {
  checkReport(document(REPORT_SECTIONS), TEXTS);
  for (const name of Object.keys(REPORT_SECTIONS)) {
    const without = Object.fromEntries(Object.entries(REPORT_SECTIONS).filter(([key]) => key !== name));
    assert.throws(() => checkReport(document(without), TEXTS), new RegExp(`section ${name} is missing`, "u"));
  }
  assert.throws(
    () => checkReport(document(withSection(REPORT_SECTIONS, "Accept-when", "all green")), TEXTS),
    /no table of criteria/u,
  );
  const unrouted = withSection(REPORT_SECTIONS, "Out-of-scope findings", "- a defect\n- another — route: rejected");
  assert.throws(
    () => checkReport(document(unrouted), TEXTS),
    (exc) =>
      exc instanceof BriefError && exc.problems.length === 1 && /finding a defect has no route/u.test(exc.message),
  );
});

test("test_open_needs_default", () => {
  const dir = root();
  const message = refusal(document(withSection(BRIEF_SECTIONS, "Open", "- D-X: which format — the owner")), dir);
  assert.ok(message.includes("D-X"));
  assert.ok(message.includes("what the stage does until it is answered"));
  assert.match(
    refusal(document(withSection(BRIEF_SECTIONS, "Open", "- D-Z: which format")), dir),
    /who answers and the default/u,
  );
  assert.match(refusal(document(withSection(BRIEF_SECTIONS, "Open", "- which format")), dir), /not 'D-<code>/u);
  checkBrief(document(withSection(BRIEF_SECTIONS, "Open", "none")), dir, TEXTS);
});

test("test_sources_resolve", () => {
  const dir = root();
  /** @param {string} body */
  const refused = (body) => refusal(document(withSection(BRIEF_SECTIONS, "Sources", body)), dir);
  assert.match(refused("- docs/adr/a.md § D14"), /neither a status/u);
  assert.match(refused("- docs/adr/gone.md § D14 — accepted"), /does not resolve/u);
  assert.match(refused("- `docs/design/gone.md@abc1234`"), /does not resolve/u);
  assert.match(refused("- /etc/hosts — read"), /absolute path/u);
  checkBrief(document(withSection(BRIEF_SECTIONS, "Sources", "- https://example.invalid/x — read")), dir, TEXTS);
  checkBrief(document(withSection(BRIEF_SECTIONS, "Sources", "none")), dir, TEXTS);
});

test("test_done_when_expected", () => {
  const dir = root();
  /** @param {string} body */
  const refused = (body) => refusal(document(withSection(BRIEF_SECTIONS, "Done when", body)), dir);
  assert.ok(refused("- R1.1\n- `uv run pytest`").includes("gate `uv run pytest` in Done when has no expected result"));
  assert.match(refused("- `uv run pytest` →"), /no expected result/u);
  checkBrief(document(withSection(BRIEF_SECTIONS, "Done when", "- `uv run pytest -q → exit 0`")), dir, TEXTS);
  checkBrief(document(withSection(BRIEF_SECTIONS, "Done when", "- `uv run pytest -q` → exit 0")), dir, TEXTS);
});

test("test_command_line", () => {
  const dir = root();
  const good = path.join(dir, "brief.md");
  fs.writeFileSync(good, document(BRIEF_SECTIONS));
  const bad = path.join(dir, "report.md");
  fs.writeFileSync(bad, "# Report\n");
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
  const ok = run(["check-brief", good, "--root", dir]);
  assert.equal(ok.code, 0);
  assert.match(ok.stdout, /follows its contract/u);
  const refused = run(["check-report", bad, "--root", dir]);
  assert.equal(refused.code, 1);
  assert.equal(refused.stderr.split("error: ").length - 1, TEXTS.report_sections.length);
  assert.equal(run(["check-brief", path.join(dir, "none.md"), "--root", dir]).code, 1);
});
