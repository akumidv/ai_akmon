/**
 * node:test for `js/tools/spec.mjs` — one test per Python test of `meta/tests/test_spec_check.py`, the
 * same names where the runner allows. The byte-level spec is the `tools/spec-check-*` scenarios of
 * `meta/conformance/scenarios`, run by `runner.py --impl node --area tools`.
 */

import { test } from "node:test";
import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { exitCode, render } from "../common/findings.mjs";
import { readAkmonTomlStrict } from "../common/record.mjs";
import { tempDir } from "../common/temp_dir.test.mjs";
import * as leaf from "./spec_parse.mjs";
import * as tool from "./spec.mjs";
import {
  applyLanding,
  check,
  main,
  pack,
  markerIsValid,
  parseAthlosGroups,
  parseSpec,
  planLanding,
  readBase,
  scenarioAthloses,
  scenarioId,
  show,
  showLines,
  showTest,
  specTexts,
} from "./spec.mjs";

const AKMON = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", "..");
const TEXTS = specTexts();

// Keep git inside each test's own folder: no outer repository, no inherited git environment.
for (const variable of ["GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"]) {
  delete process.env[variable];
}
process.env.GIT_CEILING_DIRECTORIES = path.dirname(fs.realpathSync(tempDir("akmon-spec-ceiling-")));

const RECORD = "_aitna/.akmon.toml";
const MEASUREMENTS = "_aitna/MEASUREMENTS.md";
const TEST_FILE = "tests/test_x.py";
const GOOD_TEST = `${TEST_FILE}::test_a`;
const DEFAULT_BODY = `### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The check SHALL do one.

- **R1.1 — first.** GIVEN a · WHEN b · THEN c. Test: \`unit ${GOOD_TEST}\`.
`;

/**
 * @param {string} [body]
 * @param {{stage?: string, table?: string | null}} [options]
 * @returns {string}
 */
function specText(body = DEFAULT_BODY, { stage = "accepted", table = "| A9.1 the athlos | R1 |" } = {}) {
  let text = `# Specification — a test\n\n> **Stage: ${stage}.** Design: none.\n\n${body}`;
  if (table !== null) {
    text += `\n| Athlos | Requirements |\n|---|---|\n${table}\n`;
  }
  return text;
}

/** @param {string[]} athloses */
function planText(athloses) {
  const rows = athloses.map((athlos) => `- ${athlos} · the athlos · tasks A9 · result: done`).join("\n");
  return `---\nid: A9\nname: demo\ntitle: demo\ntasks: A9\n---\n# Plan\n\n## Athlos\n\n${rows}\n`;
}

/** @param {string[]} steps */
function athlosText(steps) {
  return `---\nid: A9\nname: demo\nnext: x\n---\n\n## Steps\n\n${steps.join("\n")}\n`;
}

/**
 * @param {string} root
 * @param {string} name
 * @param {string} text
 */
function write(root, name, text) {
  const file = path.join(root, name);
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text, "utf8");
}

/**
 * A project: specs under `docs/specs/`, the ergon `A9-demo` when `steps` is given, other files as named.
 * @param {{specs?: Record<string, string>, steps?: Record<string, string[]>, files?: Record<string, string>}} [options]
 * @returns {string}
 */
function project({ specs, steps, files } = {}) {
  const root = tempDir("akmon-spec-");
  write(root, RECORD, "");
  for (const [name, text] of Object.entries(specs ?? { "a.spec.md": specText() })) {
    write(root, `docs/specs/${name}`, text);
  }
  write(root, TEST_FILE, "def test_a():\n    pass\n");
  for (const [name, text] of Object.entries(files ?? {})) {
    write(root, name, text);
  }
  if (steps !== undefined) {
    const ergon = "_aitna/.ergon/A9-demo";
    write(root, `${ergon}/PLAN.md`, planText(Object.keys(steps)));
    for (const [athlos, athlosSteps] of Object.entries(steps)) {
      write(root, `${ergon}/${athlos.split(".").at(-1)}/ATHLOS.md`, athlosText(athlosSteps));
    }
  }
  return root;
}

/** @param {readonly import("../common/findings.mjs").Finding[]} found */
const errors = (found) => found.filter((item) => item.severity === "error");

/**
 * @param {readonly import("../common/findings.mjs").Finding[]} found
 * @param {string} rule
 */
const withRule = (found, rule) => found.filter((item) => item.code === `spec.${rule}`);

/**
 * Run `main` with the process streams captured.
 * @param {string[]} argv
 * @returns {{code: number, stdout: string, stderr: string}}
 */
function run(argv) {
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

// R1 ------------------------------------------------------------------------------------

test("requirement_without_scenario", () => {
  const body = `${DEFAULT_BODY}\n### R2-rule-2 — Two · ADDED · A9.1\n\nThe check SHALL do two.\n`;
  const found = check(project({ specs: { "a.spec.md": specText(body) } }), TEXTS);
  const [finding, ...rest] = withRule(found, "requirement-no-scenario");
  assert.equal(rest.length, 0);
  assert.ok(finding.message.includes("R2"));
  assert.equal(exitCode(found), 1);
});

test("scenario_without_test", () => {
  const body = `${DEFAULT_BODY}- **R1.2 — second.** GIVEN a · WHEN b · THEN c.\n`;
  const found = check(project({ specs: { "a.spec.md": specText(body) } }), TEXTS);
  const [finding, ...rest] = withRule(found, "scenario-no-test");
  assert.equal(rest.length, 0);
  assert.ok(finding.message.includes("R1.2"));
});

// R2 ------------------------------------------------------------------------------------

/**
 * @param {string} mark
 * @returns {string}
 */
function missingTestProject(mark) {
  const body = DEFAULT_BODY.replace(GOOD_TEST, `${TEST_FILE}::test_missing`);
  return project({ specs: { "a.spec.md": specText(body) }, steps: { "A9.1": [`- [${mark}] R1.1`] } });
}

test("checked_step_missing_test", () => {
  const found = check(missingTestProject("x"), TEXTS);
  const [finding, ...rest] = withRule(found, "test-missing");
  assert.equal(rest.length, 0);
  assert.ok(finding.message.includes("test_missing"));
});

test("unchecked_step_exempt", () => {
  assert.deepEqual(errors(check(missingTestProject(" "), TEXTS)), []);
});

test("existing_tests_pass", () => {
  const body = `### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The check SHALL do one.

- **R1.1 — unit.** Test: \`unit tests/test_x.py::test_a\`.
- **R1.2 — twin.** Test: \`unit tests/test_x.py::test_a\`; \`twin js/x.test.mjs::covers a case\`; \`twin\`.
- **R1.3 — conf.** Test: \`conf conformance/scenario.toml\` (exists).
`;
  const files = { "js/x.test.mjs": 'test("covers a case", () => {});\n', "conformance/scenario.toml": "id = 1\n" };
  const steps = { "A9.1": ["- [x] R1.1", "- [x] R1.2", "- [x] R1.3"] };
  const found = check(project({ specs: { "a.spec.md": specText(body) }, steps, files }), TEXTS);
  assert.deepEqual(errors(found), []);
});

/**
 * @param {string} reference
 * @param {string} mark
 * @param {string} [measurements]
 * @returns {string}
 */
function liveProject(reference, mark, measurements = "") {
  const body = DEFAULT_BODY.replace(`unit ${GOOD_TEST}`, reference);
  return project({
    specs: { "a.spec.md": specText(body) },
    steps: { "A9.1": [`- [${mark}] R1.1`] },
    files: measurements ? { [MEASUREMENTS]: measurements } : undefined,
  });
}

test("live_needs_measurement_row", () => {
  const row = "- M12 · a probe on a named version · 2026-09 · probe\n";
  assert.ok(withRule(check(liveProject("live M12", "x"), TEXTS), "live-row").length > 0);
  assert.deepEqual(errors(check(liveProject("live M12", "x", row), TEXTS)), []);
  assert.ok(withRule(check(liveProject("live M<n>", "x", row), TEXTS), "live-row").length > 0);
  assert.deepEqual(errors(check(liveProject("live M<n>", " "), TEXTS)), []);
  assert.deepEqual(errors(check(liveProject("live M12", " "), TEXTS)), []);
});

// R3 ------------------------------------------------------------------------------------

test("scenario_without_step", () => {
  const found = check(project({ steps: { "A9.1": ["- [ ] register the tool"] } }), TEXTS);
  const [finding, ...rest] = withRule(found, "step-missing");
  assert.equal(rest.length, 0);
  assert.ok(finding.message.includes("R1.1"));
  assert.ok(finding.message.includes("A9.1"));
  assert.ok(finding.message.includes("ATHLOS.md"));
  assert.ok(finding.fix.includes("- [ ] R1.1"));
});

test("step_without_scenario", () => {
  const found = check(project({ steps: { "A9.1": ["- [ ] R1.1", "- [ ] R7.7"] } }), TEXTS);
  const [finding, ...rest] = withRule(found, "step-unknown");
  assert.equal(rest.length, 0);
  assert.ok(finding.message.includes("R7.7"));
  assert.match(finding.target, /ATHLOS\.md:\d+$/u);
});

test("tag_resolution", () => {
  const body = `### R1-rule-1 — One · ADDED · A9.1, A9.2

The check SHALL do one.

- **R1.1 — untagged: the first athlos.** Test: \`unit a.py::test_a\`.
- **R1.2 — tagged.** Test: \`unit a.py::test_a\`. · A9.2

### R2-rule-2 — Two · ADDED · A9.1–A9.3

The check SHALL do two.

- **R2.1 — a range: every athlos in it.** Test: \`unit a.py::test_a\`.
`;
  const parsed = parseSpec("a.spec.md", specText(body));
  const resolved = Object.fromEntries(
    parsed.scenarios.map((item) => [scenarioId(item), scenarioAthloses(parsed, item)]),
  );
  assert.deepEqual(resolved, { "R1.1": ["A9.1"], "R1.2": ["A9.2"], "R2.1": ["A9.1", "A9.2", "A9.3"] });
  assert.deepEqual(parseAthlosGroups("A88.1–A88.2 and A5.1"), [["A88.1", "A88.2"], ["A5.1"]]);
  assert.deepEqual(parseAthlosGroups("A88.1-A88.3"), [["A88.1", "A88.2", "A88.3"]]);
  assert.throws(() => parseAthlosGroups("A88"), { name: "ValueError", message: /not an athlos/u });
});

test("table_matches_tags", () => {
  const wrong = check(
    project({ specs: { "a.spec.md": specText(DEFAULT_BODY, { table: "| A9.1 the athlos | R2 |" }) } }),
    TEXTS,
  );
  const [finding, ...rest] = withRule(wrong, "table");
  assert.equal(rest.length, 0);
  assert.ok(finding.message.includes("A9.1"));
  assert.ok(finding.fix.includes("R1"));
  assert.deepEqual(withRule(check(project(), TEXTS), "table"), []);
  const missing = check(project({ specs: { "a.spec.md": specText(DEFAULT_BODY, { table: null }) } }), TEXTS);
  assert.ok(withRule(missing, "table-missing").length > 0);
});

test("unknown_athlos", () => {
  const body = DEFAULT_BODY.replace("A9.1", "A7.1");
  const found = check(
    project({
      specs: { "a.spec.md": specText(body, { table: "| A7.1 the athlos | R1 |" }) },
      steps: { "A9.1": ["- [ ] free text"] },
    }),
    TEXTS,
  );
  const [finding, ...rest] = withRule(found, "athlos-unknown");
  assert.equal(rest.length, 0);
  assert.ok(finding.message.includes("A7.1"));
});

test("free_text_step", () => {
  const steps = { "A9.1": ["- [ ] R1.1", "- [ ] register the tool", "- [x] Read the docs", "- [ ] move a document"] };
  assert.deepEqual(errors(check(project({ steps }), TEXTS)), []);
  const odd = { "A9.1": ["- [ ] R1.1", "- [ ] R9 something"] };
  assert.ok(withRule(check(project({ steps: odd }), TEXTS), "step-unknown").length > 0);
});

test("ambiguous_id", () => {
  const specs = { "a.spec.md": specText(), "b.spec.md": specText() };
  const bare = check(project({ specs, steps: { "A9.1": ["- [ ] R1.1"] } }), TEXTS);
  const [finding, ...rest] = withRule(bare, "step-ambiguous");
  assert.equal(rest.length, 0);
  assert.ok(finding.fix.includes("a.spec#R1.1"));
  assert.ok(finding.fix.includes("b.spec#R1.1"));
  const qualified = { "A9.1": ["- [ ] a.spec#R1.1", "- [ ] b.spec#R1.1"] };
  assert.deepEqual(errors(check(project({ specs, steps: qualified }), TEXTS)), []);
});

// R4 ------------------------------------------------------------------------------------

test("step_before_acceptance", () => {
  const proposed = { "a.spec.md": specText(DEFAULT_BODY, { stage: "proposed" }) };
  const found = check(project({ specs: proposed, steps: { "A9.1": ["- [x] R1.1"] } }), TEXTS);
  const [finding, ...rest] = withRule(found, "step-unaccepted");
  assert.equal(rest.length, 0);
  assert.ok(finding.message.includes("proposed"));
  assert.deepEqual(errors(check(project({ specs: proposed, steps: { "A9.1": ["- [ ] R1.1"] } }), TEXTS)), []);
});

const LANDED_BODY = `### R1-rule-1 — One · A9.1

The check SHALL do one.

- **R1.1 — first.** Test: \`unit ${GOOD_TEST}\`.
`;

test("landed_keeps_no_marker", () => {
  const found = check(project({ specs: { "a.spec.md": specText(DEFAULT_BODY, { stage: "landed" }) } }), TEXTS);
  assert.ok(withRule(found, "landed-marker").length > 0);
  const clean = check(project({ specs: { "a.spec.md": specText(LANDED_BODY, { stage: "landed" }) } }), TEXTS);
  assert.deepEqual(errors(clean), []);
});

test("landed_needs_every_test", () => {
  const body = LANDED_BODY.replace(GOOD_TEST, `${TEST_FILE}::test_missing`);
  const found = check(project({ specs: { "a.spec.md": specText(body, { stage: "landed" }) } }), TEXTS);
  const [finding, ...rest] = withRule(found, "test-missing");
  assert.equal(rest.length, 0);
  assert.ok(finding.message.includes("test_missing"));
});

test("markers", () => {
  const valid = [
    "ADDED",
    "ADDED (D-A89-STATE (a))",
    "MODIFIED (ADR 0004: the rung · decided by the binding)",
    "REMOVED (the old rule)",
  ];
  const invalid = ["", "ADDED?", "MODIFIED", "REMOVED", "CHANGED (x)", "MODIFIED ()", "ADDED (unbalanced", "added"];
  assert.ok(valid.every((marker) => markerIsValid(marker)));
  assert.ok(!invalid.some((marker) => markerIsValid(marker)));
  const parsed = parseSpec(
    "a.spec.md",
    "### R1-rule-1 — T · MODIFIED (the rule · of (the other) doc) · A9.1\n### R2-rule-2 — T · WRONG · A9.1\n",
  );
  assert.deepEqual(
    parsed.requirements.map((item) => item.marker),
    ["MODIFIED (the rule · of (the other) doc)", "WRONG"],
  );
  assert.deepEqual(parsed.requirements[0].groups, [["A9.1"]]);
});

test("marker_findings", () => {
  const found = check(project({ specs: { "a.spec.md": specText(DEFAULT_BODY.replace("ADDED", "WRONG")) } }), TEXTS);
  const [finding, ...rest] = withRule(found, "marker");
  assert.equal(rest.length, 0);
  assert.ok(finding.message.includes("WRONG"));
});

/**
 * @param {string} stage
 * @returns {Record<string, string>}
 */
function modifiedSpecs(stage) {
  const modifying = DEFAULT_BODY.replace("ADDED (D-X (a))", "MODIFIED (a.spec R1: the first rule)");
  return { "a.spec.md": specText(), "b.spec.md": specText(modifying, { stage }) };
}

test("modified_marks_stale", () => {
  const found = check(project({ specs: modifiedSpecs("accepted") }), TEXTS);
  const [finding, ...rest] = withRule(found, "stale");
  assert.equal(rest.length, 0);
  assert.equal(finding.severity, "warn");
  assert.ok(finding.message.includes("a.spec.md"));
  assert.equal(exitCode(found), 0);
  const landed = modifiedSpecs("landed");
  landed["b.spec.md"] = specText(LANDED_BODY, { stage: "landed" });
  assert.deepEqual(withRule(check(project({ specs: landed }), TEXTS), "stale"), []);
});

test("open_marker", () => {
  const body = `${DEFAULT_BODY}\nThe window is [OPEN D-WINDOW: how long?] and \`[OPEN D-IGNORED: in code]\`.\n`;
  const accepted = check(project({ specs: { "a.spec.md": specText(body) } }), TEXTS);
  const [finding, ...rest] = withRule(accepted, "open-marker");
  assert.equal(rest.length, 0);
  assert.ok(finding.message.includes("D-WINDOW"));
  const proposed = check(project({ specs: { "a.spec.md": specText(body, { stage: "proposed" }) } }), TEXTS);
  const [listed, ...others] = withRule(proposed, "open-listed");
  assert.equal(others.length, 0);
  assert.equal(listed.severity, "warn");
  assert.deepEqual(withRule(proposed, "open-marker"), []);
  assert.equal(exitCode(proposed), 0);
});

// R5 ------------------------------------------------------------------------------------

test("registered_in_check_table", () => {
  const record = /** @type {{check: Record<string, string>}} */ (
    readAkmonTomlStrict(path.join(AKMON, "meta", ".akmon.toml"))
  );
  assert.equal(record.check.spec, "python3 tools/spec.py check");
});

test("track_specs_pass", () => {
  // The plans are the developer's machine: the track passes on the specifications alone, as in CI.
  const found = check(AKMON, TEXTS, { plans: () => null });
  assert.deepEqual(errors(found), []);
  assert.ok(found.some((item) => item.code === "spec.summary"));
});

test("finding_names_fix", () => {
  const body = `\n${DEFAULT_BODY}\n### R2-rule-2 — Two · ADDED · A9.1\n\nThe check SHALL do two.\n`;
  const root = project({ specs: { "a.spec.md": specText(body) } });
  const found = check(root, TEXTS);
  const [finding, ...rest] = withRule(found, "requirement-no-scenario");
  assert.equal(rest.length, 0);
  const cut = finding.target.lastIndexOf(":");
  const file = finding.target.slice(0, cut);
  const line = Number(finding.target.slice(cut + 1));
  const text = fs.readFileSync(path.join(root, file), "utf8").split("\n");
  assert.equal(file, "docs/specs/a.spec.md");
  assert.ok(text[line - 1].startsWith("### R2-"));
  assert.ok(finding.fix.includes('add a line "- **R2.1 — '));
  assert.ok(found.every((item) => item.fix));
  const rendered = render(finding);
  assert.ok(rendered.includes("spec.requirement-no-scenario"));
  assert.ok(rendered.includes("docs/specs/a.spec.md"));
});

test("reference_from_project_root", () => {
  const absolute = `/home/me/repo/${TEST_FILE.replace("tests/", "meta/tests/")}::test_a`;
  const body = `### R1-rule-1 — One · A9.1

The check SHALL do one.

- **R1.1 — from the root.** Test: \`unit meta/tests/test_x.py::test_a\`.
- **R1.2 — bare, with the record's root.** Test: \`unit test_x.py::test_a\`.
- **R1.3 — absolute.** Test: \`unit ${absolute}\`.
`;
  const found = check(
    project({
      specs: { "a.spec.md": specText(body, { stage: "landed", table: "| A9.1 the athlos | R1 |" }) },
      files: { [RECORD]: '[test]\nroot = "meta/tests"\n', "meta/tests/test_x.py": "def test_a():\n    pass\n" },
    }),
    TEXTS,
  );
  const [finding, ...rest] = errors(found);
  assert.equal(rest.length, 0);
  assert.equal(finding.code, "spec.reference-absolute");
  assert.ok(finding.message.includes("R1.3"));
  assert.ok(finding.fix.includes("meta/tests/test_x.py"));
  const withoutRoot = check(
    project({ specs: { "a.spec.md": specText(body, { stage: "landed" }) }, files: { "meta/tests/test_x.py": "" } }),
    TEXTS,
  );
  assert.equal(errors(withoutRoot).filter((item) => item.code === "spec.reference-bare").length, 1);
});

test("no_plans_skips_plan_rules", () => {
  const body = `${DEFAULT_BODY.replace(GOOD_TEST, `${TEST_FILE}::test_missing`)}\n### R2-rule-2 — Two · ADDED · A9.1\n\nSHALL.\n`;
  const found = check(
    project({ specs: { "a.spec.md": specText(body, { table: "| A9.1 the athlos | R1 |" }) } }),
    TEXTS,
  );
  const [skipped, ...rest] = withRule(found, "plans-skipped");
  assert.equal(rest.length, 0);
  assert.ok(skipped.message.includes("steps-against-scenarios"));
  assert.ok(skipped.message.includes("declared-athlos"));
  assert.equal(skipped.severity, "ok");
  assert.deepEqual(withRule(found, "athlos-unknown"), []);
  assert.deepEqual(withRule(found, "step-missing"), []);
  assert.deepEqual(withRule(found, "test-missing"), []); // no plans: every step reads as unchecked
  assert.ok(withRule(found, "requirement-no-scenario").length > 0); // the other rules still run
});

// R7 ------------------------------------------------------------------------------------

/**
 * Every `*.spec.md` below `dir`, sorted by path.
 * @param {string} dir
 * @returns {string[]}
 */
function specFilesUnder(dir) {
  if (!fs.existsSync(dir)) {
    return [];
  }
  return fs
    .readdirSync(dir, { recursive: true, encoding: "utf8" })
    .filter((name) => name.endsWith(".spec.md"))
    .map((name) => path.join(dir, name))
    .sort();
}

/**
 * @param {string} text
 * @returns {string}
 */
function designLink(text) {
  const header = text.split("\n### ")[0];
  const match = /Design:\s*\[[^\]]*\]\(([^)]+)\)/u.exec(header);
  return match ? match[1] : "";
}

test("specs_live_in_docs_specs", () => {
  assert.deepEqual(specFilesUnder(path.join(AKMON, "docs", "design")), []);
  const specs = specFilesUnder(path.join(AKMON, "docs", "specs"));
  assert.ok(specs.length > 0);
  for (const spec of specs) {
    const link = designLink(fs.readFileSync(spec, "utf8"));
    assert.ok(link, `${spec}: no Design: link`);
    const design = path.resolve(path.dirname(spec), link);
    assert.ok(fs.existsSync(design) && fs.statSync(design).isFile(), `${spec}: Design: ${link} does not resolve`);
    const folder = path.relative(path.join(AKMON, "docs", "specs"), path.dirname(spec));
    assert.equal(
      path.relative(path.join(AKMON, "docs", "design"), path.dirname(design)),
      folder,
      `${spec}: not in its design's folder`,
    );
    const back = [...fs.readFileSync(design, "utf8").matchAll(/\]\(([^)#]+\.spec\.md)/gu)].map((match) => match[1]);
    assert.ok(
      back.some((target) => path.resolve(path.dirname(design), target) === spec),
      `${design}: no link to ${spec}`,
    );
  }
});

test("spec_name_unique", () => {
  const found = check(project({ specs: { "a/x.spec.md": specText(), "b/x.spec.md": specText() } }), TEXTS);
  const [finding, ...rest] = withRule(found, "name-twice");
  assert.equal(rest.length, 0);
  assert.ok(finding.message.includes("docs/specs/a/x.spec.md"));
  assert.ok(finding.message.includes("docs/specs/b/x.spec.md"));
  assert.equal(exitCode(found), 1);
  assert.deepEqual(withRule(check(project({ specs: { "a/x.spec.md": specText() } }), TEXTS), "name-twice"), []);
});

// R8 ------------------------------------------------------------------------------------

/**
 * @param {Iterable<number>} numbers
 * @param {string} athlos
 * @param {string} [marker]
 * @returns {string}
 */
function numberedBody(numbers, athlos, marker = "") {
  const tail = marker ? ` · ${marker}` : "";
  return [...numbers]
    .map(
      (number) =>
        `### R${number}-rule-${number} — Rule ${number}${tail} · ${athlos}\n\nThe check SHALL do ${number}.\n\n` +
        `- **R${number}.1 — case.** Test: \`unit ${GOOD_TEST}\`.\n\n`,
    )
    .join("");
}

/**
 * @param {string} [athlos]
 * @returns {string}
 */
function landedX(athlos = "A9.2") {
  return specText(numberedBody([1, 2, 3], athlos), { stage: "landed", table: `| ${athlos} the athlos | R1–R3 |` });
}

/**
 * @param {string} body
 * @param {string} [stage]
 * @returns {string}
 */
function deltaText(body, stage = "accepted") {
  return `# Delta — a test\n\n> **Stage: ${stage}.** Delta of: [x](x.spec.md).\n\n${body}`;
}

test("delta_read_with_its_spec", () => {
  const delta = deltaText(numberedBody([4], "A9.1", "ADDED"));
  const steps = { "A9.1": ["- [x] R4.1"], "A9.2": ["- [x] R1.1", "- [x] R2.1", "- [x] R3.1"] };
  const found = check(project({ specs: { "x.spec.md": landedX(), "x.A9.1.delta.spec.md": delta }, steps }), TEXTS);
  assert.deepEqual(errors(found), []);
  assert.deepEqual(withRule(found, "step-unknown"), []);
  // the delta and its specification are one name for a step: a base that also tags A9.1 is no ambiguity
  const same = { "x.spec.md": landedX("A9.1"), "x.A9.1.delta.spec.md": delta };
  const both = { "A9.1": ["- [x] R1.1", "- [x] R2.1", "- [x] R3.1", "- [x] R4.1"] };
  assert.deepEqual(errors(check(project({ specs: same, steps: both }), TEXTS)), []);
  const missing = check(project({ specs: same, steps: { "A9.1": ["- [x] R1.1", "- [x] R2.1", "- [x] R3.1"] } }), TEXTS);
  const [step, ...rest] = withRule(missing, "step-missing");
  assert.equal(rest.length, 0);
  assert.ok(step.message.includes("R4.1"));
  assert.ok(step.target.startsWith("docs/specs/x.A9.1.delta.spec.md"));
});

test("delta_needs_landed_spec", () => {
  const delta = deltaText(numberedBody([4], "A9.1", "ADDED"));
  const alone = check(project({ specs: { "x.A9.1.delta.spec.md": delta } }), TEXTS);
  const [finding, ...rest] = withRule(alone, "delta-spec-missing");
  assert.equal(rest.length, 0);
  assert.ok(finding.message.includes("docs/specs/x.spec.md"));
  const body = numberedBody([1, 2, 3], "A9.2", "ADDED (D-X (a))");
  const accepted = specText(body, { table: "| A9.2 the athlos | R1–R3 |" });
  const unlanded = check(project({ specs: { "x.spec.md": accepted, "x.A9.1.delta.spec.md": delta } }), TEXTS);
  const [second, ...others] = withRule(unlanded, "delta-spec-unlanded");
  assert.equal(others.length, 0);
  assert.ok(second.message.includes("docs/specs/x.spec.md"));
  assert.ok(second.message.includes("accepted"));
});

test("delta_numbers_unique", () => {
  const four = deltaText(numberedBody([4], "A9.1", "ADDED"));
  const other = deltaText(numberedBody([4], "A9.3", "ADDED"));
  const specs = { "x.spec.md": landedX(), "x.A9.1.delta.spec.md": four, "x.A9.3.delta.spec.md": other };
  const [first, ...rest] = withRule(check(project({ specs }), TEXTS), "delta-number");
  assert.equal(rest.length, 0);
  assert.ok(first.message.includes("docs/specs/x.A9.1.delta.spec.md"));
  assert.ok(first.message.includes("docs/specs/x.A9.3.delta.spec.md"));
  assert.ok(first.fix.includes("R5"));
  const two = deltaText(numberedBody([2], "A9.1", "ADDED"));
  const [second, ...others] = withRule(
    check(project({ specs: { "x.spec.md": landedX(), "x.A9.1.delta.spec.md": two } }), TEXTS),
    "delta-number",
  );
  assert.equal(others.length, 0);
  assert.ok(second.message.includes("docs/specs/x.spec.md"));
  assert.ok(second.message.includes("docs/specs/x.A9.1.delta.spec.md"));
  assert.ok(second.fix.includes("R4"));
});

test("delta_order_by_athlos", () => {
  const two = deltaText(numberedBody([4], "A9.2", "ADDED"));
  const ten = deltaText(numberedBody([4], "A9.10", "ADDED"));
  const specs = { "x.spec.md": landedX("A9.3"), "x.A9.2.delta.spec.md": two, "x.A9.10.delta.spec.md": ten };
  const [finding, ...rest] = withRule(check(project({ specs }), TEXTS), "delta-number");
  assert.equal(rest.length, 0);
  assert.ok(finding.target.startsWith("docs/specs/x.A9.10.delta.spec.md"));
  assert.ok(finding.message.includes("holds R4"));
  assert.ok(!finding.message.includes("higher"));
});

test("delta_changes_an_existing_number", () => {
  const body =
    numberedBody([9], "A9.1", "MODIFIED (x.spec R9: the rule)") + numberedBody([2], "A9.1", "REMOVED (the rule of R2)");
  const found = check(project({ specs: { "x.spec.md": landedX(), "x.A9.1.delta.spec.md": deltaText(body) } }), TEXTS);
  const [finding, ...rest] = withRule(found, "delta-change-unknown");
  assert.equal(rest.length, 0);
  assert.ok(finding.message.includes("R9"));
  assert.ok(finding.message.includes("docs/specs/x.spec.md"));
  assert.equal(exitCode(found), 1);
});

test("delta_never_landed", () => {
  const delta = deltaText(numberedBody([4], "A9.1"), "landed");
  const found = check(project({ specs: { "x.spec.md": landedX(), "x.A9.1.delta.spec.md": delta } }), TEXTS);
  const [finding, ...rest] = withRule(found, "delta-landed");
  assert.equal(rest.length, 0);
  assert.ok((finding.message + finding.fix).includes("landing deletes"));
  assert.deepEqual(withRule(found, "landed-marker"), []);
});

test("delta_name_malformed_is_a_finding", () => {
  const delta = deltaText(numberedBody([4], "A9.1", "ADDED"));
  for (const name of ["x.delta.spec.md", "y.a9.delta.spec.md"]) {
    const found = run(["check", "--root", project({ specs: { "x.spec.md": landedX(), [name]: delta } })]);
    assert.equal(found.code, 1, name);
    assert.ok(found.stdout.includes("spec.delta-name"), found.stdout);
    assert.ok(found.stdout.includes(name), found.stdout);
    assert.ok(!found.stderr.includes("Error"), found.stderr);
  }
});

test("delta_named_by_athlos", () => {
  const delta = deltaText(numberedBody([4], "A9.1", "ADDED"));
  const wrong = check(project({ specs: { "x.spec.md": landedX(), "x.A9.delta.spec.md": delta } }), TEXTS);
  const [finding, ...rest] = withRule(wrong, "delta-name");
  assert.equal(rest.length, 0);
  assert.ok(finding.message.includes("x.A9.delta.spec.md"));
  assert.ok(finding.fix.includes("x.A9.1.delta.spec.md"), "the fix names the form with the athlos");
  const right = check(project({ specs: { "x.spec.md": landedX(), "x.A9.1.delta.spec.md": delta } }), TEXTS);
  assert.deepEqual(withRule(right, "delta-name"), []);
  assert.deepEqual(errors(right), []);
});

test("delta_stale_fix_names_the_athlos", () => {
  const delta = deltaText(numberedBody([2], "A9.1", "MODIFIED (x.spec R2: the rule)"));
  const root = project({ specs: { "x.spec.md": landedX(), "x.A9.1.delta.spec.md": delta } });
  assert.equal(run(["check", "--root", root]).code, 0);
  const [finding, ...rest] = withRule(check(root, TEXTS), "stale");
  assert.equal(rest.length, 0);
  assert.ok(!finding.fix.includes(".delta.spec.md"));
  assert.ok(finding.fix.includes("A9.1"));
  assert.ok(finding.fix.includes("x.spec.md"));
});

test("proposed_delta_checked_step_fix", () => {
  const delta = deltaText(numberedBody([4], "A9.1", "ADDED"), "proposed");
  const steps = { "A9.1": ["- [x] R4.1"], "A9.2": ["- [x] R1.1", "- [x] R2.1", "- [x] R3.1"] };
  const root = project({ specs: { "x.spec.md": landedX(), "x.A9.1.delta.spec.md": delta }, steps });
  const found = run(["check", "--root", root]);
  assert.equal(found.code, 1);
  assert.ok(found.stdout.includes("spec.step-unaccepted"));
  const [finding, ...rest] = withRule(check(root, TEXTS), "step-unaccepted");
  assert.equal(rest.length, 0);
  assert.ok(!finding.fix.includes(".delta.spec.md"));
  assert.ok(finding.fix.includes("A9.1"));
  assert.ok(finding.fix.includes("x.spec.md"));
});

// R9 ------------------------------------------------------------------------------------

test("ground_required", () => {
  const bare = DEFAULT_BODY.replace("ADDED (D-X (a))", "ADDED");
  const found = check(project({ specs: { "x.spec.md": specText(bare) } }), TEXTS);
  const [finding, ...rest] = withRule(found, "ground-missing");
  assert.equal(rest.length, 0);
  assert.ok(finding.message.includes("R1"));
  assert.ok(finding.fix.includes("ADDED (<decision>)"));
  const delta = deltaText(numberedBody([4], "A9.1", "ADDED"));
  const inDelta = check(project({ specs: { "x.spec.md": landedX(), "x.A9.1.delta.spec.md": delta } }), TEXTS);
  assert.deepEqual(withRule(inDelta, "ground-missing"), []);
  assert.deepEqual(withRule(check(project(), TEXTS), "ground-missing"), []);
  const off = project({
    specs: { "x.spec.md": specText(bare) },
    files: { [RECORD]: "[spec]\nrequire_ground = false\n" },
  });
  assert.deepEqual(withRule(check(off, TEXTS), "ground-missing"), []);
  const wrong = run(["check", "--root", project({ files: { [RECORD]: '[spec]\nrequire_ground = "no"\n' } })]);
  assert.equal(wrong.code, 2);
  assert.ok(wrong.stdout.startsWith("error: "));
  assert.ok(wrong.stdout.includes("require_ground"));
});

test("show_test", () => {
  const body = DEFAULT_BODY.replace("ADDED (D-X (a))", "ADDED (ADR 0034/D17)");
  const text = specText(body).replace("Design: none.", "Design: [x](../design/x.md).");
  const root = project({ specs: { "x.spec.md": text } });
  const shown = run(["show", "--root", root, "--test", GOOD_TEST]);
  assert.equal(shown.code, 0);
  for (const piece of ["x#R1.1", "first", "One", "ADR 0034/D17", "A9.1", "docs/design/x.md", "docs/specs/x.spec.md"]) {
    assert.ok(shown.stdout.includes(piece), piece);
  }
  assert.equal(showTest(root, GOOD_TEST, TEXTS).length, 6);
  const none = run(["show", "--root", root, "--test", `${TEST_FILE}::test_other`]);
  assert.equal(none.code, 1);
  assert.ok(none.stdout.includes("no scenario names"));
  const absolute = run(["show", "--root", root, "--test", `/home/me/${GOOD_TEST}`]);
  assert.equal(absolute.code, 2);
  assert.ok(absolute.stdout.startsWith("error: --test "));
});

test("ground_off_warns", () => {
  const bare = DEFAULT_BODY.replace("ADDED (D-X (a))", "ADDED");
  const off = project({
    specs: { "x.spec.md": specText(bare) },
    files: { [RECORD]: "[spec]\nrequire_ground = false\n" },
  });
  const found = check(off, TEXTS);
  assert.equal(exitCode(found), 0);
  const warned = found.filter((item) => item.severity === "warn" && item.message.includes("R1"));
  assert.equal(warned.length, 1);
  assert.ok(warned[0].fix.includes("ADDED (<decision>)"));
});

/**
 * @param {string} reference
 * @returns {string}
 */
function classTestProject(reference) {
  const body = DEFAULT_BODY.replace(`unit ${GOOD_TEST}`, `unit ${reference}`);
  return project({ specs: { "x.spec.md": specText(body) } });
}

test("show_test_pytest_ids", () => {
  const plain = classTestProject(GOOD_TEST);
  assert.ok(showTest(plain, `${GOOD_TEST}[case-1]`, TEXTS).length > 0);
  assert.ok(showTest(plain, `${TEST_FILE}::TestX::test_a`, TEXTS).length > 0);
  const held = classTestProject(`${TEST_FILE}::TestA::test_a`);
  assert.ok(showTest(held, `${TEST_FILE}::TestA::test_a[x]`, TEXTS).length > 0);
  assert.deepEqual(showTest(held, `${TEST_FILE}::TestB::test_a`, TEXTS), []);
  assert.deepEqual(showTest(held, GOOD_TEST, TEXTS), []);
});

test("show_test_absolute_hint", () => {
  const root = project();
  const inside = run(["show", "--root", root, "--test", `${path.join(root, TEST_FILE)}::test_a`]);
  assert.equal(inside.code, 2);
  assert.ok(inside.stdout.includes(`write the path from the project root: ${GOOD_TEST}`), inside.stdout);
  const outside = run(["show", "--root", root, "--test", "/nowhere/y.py::test_b"]);
  assert.equal(outside.code, 2);
  assert.ok(!outside.stdout.includes("<"), outside.stdout);
});

test("show_test_delta_design", () => {
  const base = landedX().replace("Design: none.", "Design: [x](../design/x.md).");
  const delta = deltaText(numberedBody([4], "A9.1", "ADDED"));
  const root = project({ specs: { "x.spec.md": base, "x.A9.1.delta.spec.md": delta } });
  const shown = showTest(root, GOOD_TEST, TEXTS).filter((line) => line.includes("design:"));
  assert.ok(shown.length > 0);
  assert.ok(shown.every((line) => line.endsWith("docs/design/x.md")));
});

test("design_link_keeps_table", () => {
  const text = `# S\n\n| Athlos | Requirements |\n|---|---|\n| A9.1 the athlos, Design: [x](../d.md) | R1 |\n\n${DEFAULT_BODY}`;
  const spec = parseSpec("docs/specs/x.spec.md", text);
  assert.equal(spec.design, "../d.md");
  assert.deepEqual(
    spec.table.map((row) => row.athlos),
    ["A9.1"],
  );
});

// the command line ---------------------------------------------------------------------

test("main_exit_codes", () => {
  const ok = run(["check", "--root", project()]);
  assert.equal(ok.code, 0);
  assert.ok(ok.stdout.includes("OK spec.summary"));
  const bad = run(["check", "--root", project({ specs: { "a.spec.md": specText(DEFAULT_BODY, { table: null }) } })]);
  assert.equal(bad.code, 1);
  assert.ok(bad.stdout.includes("ERROR spec.table-missing"));
  const broken = run(["check", "--root", project({ files: { [RECORD]: "[spec]\npaths = 3\n" } })]);
  assert.equal(broken.code, 2);
  assert.ok(broken.stdout.startsWith("error: "));
});

test("main_usage_errors", () => {
  assert.deepEqual(run([]), {
    code: 2,
    stdout: "",
    stderr: "spec.mjs: error: the following arguments are required: command\n",
  });
  assert.deepEqual(run(["show"]), {
    code: 2,
    stdout: "",
    stderr: "spec.mjs show: error: one of the arguments athlos --test is required\n",
  });
  assert.deepEqual(run(["show", "A9.1", "--test", GOOD_TEST]), {
    code: 2,
    stdout: "",
    stderr: "spec.mjs show: error: argument --test: not allowed with argument athlos\n",
  });
  assert.equal(run(["--help"]).code, 0);
});

test("unusable_globs_are_refused", () => {
  for (const [glob, why] of [
    ['""', "it is empty"],
    ['"/abs/*.md"', "it is absolute"],
    ['"../x/*.md"', "it holds a .. component"],
  ]) {
    const found = run(["check", "--root", project({ files: { [RECORD]: `[spec]\npaths = [${glob}]\n` } })]);
    assert.equal(found.code, 2, glob);
    assert.ok(found.stdout.includes(why), found.stdout);
  }
});

// show (A89.2, R6.5) -------------------------------------------------------------------

test("show_states", () => {
  const body =
    DEFAULT_BODY +
    "- **R1.2 — second.** GIVEN a · WHEN b · THEN c. Test: `unit tests/test_x.py::test_missing`.\n" +
    `- **R1.3 — third.** GIVEN a · WHEN b · THEN c. Test: \`unit ${GOOD_TEST}\`.\n`;
  const root = project({
    specs: { "a.spec.md": specText(body) },
    steps: { "A9.1": ["- [x] R1.1", "- [x] R1.2", "- [ ] R1.3", "- [ ] write it"] },
  });
  const states = show(root, TEXTS, "A9.1");
  assert.deepEqual(
    states.map((item) => [item.step, item.state]),
    [
      ["R1.1", "done"],
      ["R1.2", "failing"],
      ["R1.3", "open"],
      ["write it", "open"],
    ],
  );
  assert.ok(states[1].reason.includes("test_missing"));
  assert.equal(showLines(states, "A9.1", TEXTS).at(-1), "A9.1: 1 done, 1 failing, 2 open");
});

test("show_unknown_athlos", () => {
  const root = project({ steps: { "A9.1": ["- [ ] R1.1"] } });
  const refused = run(["show", "A9.7", "--root", root]);
  assert.equal(refused.code, 2);
  assert.ok(refused.stdout.includes("A9.7"));
});

// land (A89.2, R6.6 and R8.7) ----------------------------------------------------------

const LAND_SPEC = `# Specification — a land test

> **Stage: accepted.** Design: [the design](../design/x.md).

### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The check SHALL do one.

- **R1.1 — first.** GIVEN a · WHEN b · THEN c. Test: \`unit ${GOOD_TEST}\`.

### R2-rule-2 — Two · MODIFIED (other.spec R5: the old sentence) · A9.2

The check SHALL do two.

- **R2.1 — second.** GIVEN a · WHEN b · THEN c. Test: \`unit ${GOOD_TEST}\`.

### R3-rule-3 — Three · REMOVED (the old rule) · A9.1

The check SHALL NOT do three.

- **R3.1 — third.** GIVEN a · WHEN b · THEN c. Test: \`unit ${GOOD_TEST}\`.

| Athlos | Requirements |
|---|---|
| A9.1 the first athlos | R1, R3 |
| A9.2 the second athlos | R2 |
`;

/**
 * A project whose specifications live in `specs/`, with an ergon of the athloses A9.1 and A9.2.
 * @param {{done?: string[], files?: Record<string, string>, athloses?: string[]}} [options]
 * @returns {string}
 */
function landProject({ done = ["A9.1", "A9.2"], files = {}, athloses = ["A9.1", "A9.2"] } = {}) {
  const root = tempDir("akmon-spec-land-");
  write(root, RECORD, '[spec]\npaths = ["specs/**/*.spec.md"]\n');
  write(root, "specs/x.spec.md", LAND_SPEC);
  write(root, TEST_FILE, "def test_a():\n    pass\n");
  const ergon = "_aitna/.ergon/A9-demo";
  write(root, `${ergon}/PLAN.md`, planText(athloses));
  write(root, `${ergon}/1/ATHLOS.md`, athlosText(["- [x] R1.1", done.includes("A9.1") ? "- [x] R3.1" : "- [ ] R3.1"]));
  write(root, `${ergon}/2/ATHLOS.md`, athlosText([done.includes("A9.2") ? "- [x] R2.1" : "- [ ] R2.1"]));
  for (const [name, text] of Object.entries(files)) {
    write(root, name, text);
  }
  return root;
}

test("land_preview_and_apply", () => {
  const root = landProject();
  const file = path.join(root, "specs/x.spec.md");
  const before = fs.readFileSync(file, "utf8");
  const preview = run(["land", "A9.1", "--root", root]);
  assert.equal(preview.code, 0);
  assert.ok(preview.stdout.includes("R1") && preview.stdout.includes("R3"));
  assert.ok(!preview.stdout.includes("R2: "), "the markers tagged A9.2 are not resolved");
  assert.ok(preview.stdout.includes("design/x.md"));
  assert.equal(fs.readFileSync(file, "utf8"), before, "a preview writes nothing");

  const applied = run(["land", "A9.1", "--apply", "--root", root]);
  assert.equal(applied.code, 0);
  assert.ok(applied.stdout.includes("git commit") && applied.stdout.includes("A9.1"));
  const text = fs.readFileSync(file, "utf8");
  assert.ok(text.includes("### R1-rule-1 — One · ground D-X (a) · A9.1") && !text.includes("ADDED"));
  assert.ok(!text.split("| Athlos")[0].includes("R3"), "the removed requirement and its scenario leave the file");
  assert.ok(text.includes("MODIFIED (other.spec R5: the old sentence)"), "the other athlos's marker stays");
  assert.ok(text.includes("Stage: accepted"), "the stage stays while a marker is left");

  assert.deepEqual(errors(check(root, TEXTS)), [], "the whole check is clean after a landing, the removed steps gone");

  assert.equal(run(["land", "A9.2", "--apply", "--root", root]).code, 0);
  assert.ok(fs.readFileSync(file, "utf8").includes("Stage: landed"), "the last marker sets landed");
  assert.deepEqual(errors(check(root, TEXTS)), []);
});

test("land_refuses_an_athlos_that_is_not_done", () => {
  const root = landProject({ done: ["A9.2"] });
  planLanding(root, TEXTS, "A9.1"); // previewing is allowed
  assert.throws(() => applyLanding(root, TEXTS, "A9.1"), /R3\.1/u);
});

const DELTA = `# Delta — a land test

> **Stage: accepted.** Delta of: [x](x.spec.md).

### R4-rule-4 — Four · ADDED · A9.3

The check SHALL do four.

- **R4.1 — fourth.** GIVEN a · WHEN b · THEN c. Test: \`unit ${GOOD_TEST}\`.

| Athlos | Requirements |
|---|---|
| A9.3 the delta athlos | R4 |
`;

test("land_merges_delta", () => {
  let landed = LAND_SPEC.replace("accepted", "landed");
  for (const marker of [
    " ADDED (D-X (a)) ·",
    " MODIFIED (other.spec R5: the old sentence) ·",
    " REMOVED (the old rule) ·",
  ]) {
    landed = landed.replace(marker, "");
  }
  const root = landProject({
    athloses: ["A9.1", "A9.2", "A9.3"],
    files: {
      "specs/x.spec.md": landed,
      "specs/x.A9.3.delta.spec.md": DELTA,
      "_aitna/.ergon/A9-demo/3/ATHLOS.md": athlosText(["- [x] R4.1"]),
    },
  });
  applyLanding(root, TEXTS, "A9.3");
  const merged = parseSpec("x.spec.md", fs.readFileSync(path.join(root, "specs/x.spec.md"), "utf8"));
  assert.deepEqual(
    merged.requirements.map((item) => item.number),
    [1, 2, 3, 4],
  );
  assert.equal(merged.requirements[3].marker, "");
  assert.equal(merged.stage, "landed");
  assert.ok(!fs.existsSync(path.join(root, "specs/x.A9.3.delta.spec.md")), "the delta file is deleted");
  assert.deepEqual(new Set(merged.table.map((row) => row.athlos)), new Set(["A9.1", "A9.2", "A9.3"]));
});

const ERGON = "_aitna/.ergon/A9-demo";

/**
 * @param {string} root
 * @param {number} number
 * @returns {string[]}
 */
function stepsOf(root, number) {
  const file = path.join(root, ERGON, String(number), "ATHLOS.md");
  return fs
    .readFileSync(file, "utf8")
    .split("\n")
    .filter((line) => line.startsWith("- ["));
}

/** @param {string} root */
function tableOf(root) {
  return fs
    .readFileSync(path.join(root, "specs/x.spec.md"), "utf8")
    .split("\n")
    .filter((line) => line.startsWith("| A9."));
}

/** @returns {string} the land specification with every marker resolved and the stage landed */
function landedSpec() {
  let landed = LAND_SPEC.replace("accepted", "landed");
  for (const marker of [
    " ADDED (D-X (a)) ·",
    " MODIFIED (other.spec R5: the old sentence) ·",
    " REMOVED (the old rule) ·",
  ]) {
    landed = landed.replace(marker, "");
  }
  return landed;
}

test("land_rewrites_only_the_rows_that_differ", () => {
  let extra = "";
  for (const n of [4, 5, 6]) {
    extra += `### R${n}-rule-${n} — N${n} · A9.3\n\nThe check SHALL do ${n}.\n\n`;
    extra += `- **R${n}.1 — s.** GIVEN a · WHEN b · THEN c. Test: \`unit ${GOOD_TEST}\`.\n\n`;
  }
  const text =
    LAND_SPEC.replace("| Athlos | Requirements |", `${extra}| Athlos | Requirements |`).replace(/\n+$/u, "\n") +
    "| A9.3 the third  athlos | R4, R5, R6 |\n";
  const root = landProject({ files: { "specs/x.spec.md": text } });
  const before = tableOf(root);
  applyLanding(root, TEXTS, "A9.1");
  const after = tableOf(root);
  assert.equal(after[0], "| A9.1 the first athlos | R1 |", "the row whose requirements changed is rewritten");
  assert.deepEqual(after.slice(1), before.slice(1), "every other row is byte-identical");
});

test("land_appends_a_row_for_a_new_athlos_and_keeps_the_others", () => {
  const landed = landedSpec().replace("| A9.1 the first athlos | R1, R3 |", "| A9.1  the first athlos | R1, R3 |");
  const root = landProject({
    athloses: ["A9.1", "A9.2", "A9.3"],
    files: {
      "specs/x.spec.md": landed,
      "specs/x.A9.3.delta.spec.md": DELTA,
      [`${ERGON}/3/ATHLOS.md`]: athlosText(["- [x] R4.1"]),
    },
  });
  applyLanding(root, TEXTS, "A9.3");
  const rows = tableOf(root);
  assert.equal(rows[0], "| A9.1  the first athlos | R1, R3 |", "an untouched row keeps its bytes");
  assert.equal(rows.at(-1), "| A9.3 the delta athlos | R4 |", "a new athlos gets a row");
});

const SHARED_SPEC = `# Specification — a shared requirement

> **Stage: accepted.** Design: [the design](../design/x.md).

### R1-rule-1 — One · ADDED · A9.1, A9.2

The check SHALL do one.

- **R1.1 — first.** GIVEN a · WHEN b · THEN c. Test: \`unit ${GOOD_TEST}\`.
- **R1.2 — second.** GIVEN a · WHEN b · THEN c. Test: \`unit ${GOOD_TEST}\`. · A9.2

| Athlos | Requirements |
|---|---|
| A9.1 the first athlos | R1 |
| A9.2 the second athlos | R1 |
`;

test("land_shared_requirement_waits", () => {
  const root = landProject({
    files: {
      "specs/x.spec.md": SHARED_SPEC,
      [`${ERGON}/1/ATHLOS.md`]: athlosText(["- [x] R1.1"]),
      [`${ERGON}/2/ATHLOS.md`]: athlosText(["- [ ] R1.2"]),
    },
  });
  const first = run(["land", "A9.1", "--apply", "--root", root]);
  assert.equal(first.code, 0);
  assert.ok(first.stdout.includes("R1 waits for A9.2"));
  const file = path.join(root, "specs/x.spec.md");
  let text = fs.readFileSync(file, "utf8");
  assert.ok(text.includes("### R1-rule-1 — One · ADDED · A9.1, A9.2"), "the marker stays");
  assert.ok(text.includes("Stage: accepted"), "the stage is not landed");

  write(root, `${ERGON}/2/ATHLOS.md`, athlosText(["- [x] R1.2"]));
  assert.equal(run(["land", "A9.2", "--apply", "--root", root]).code, 0);
  text = fs.readFileSync(file, "utf8");
  assert.ok(
    text.includes("### R1-rule-1 — One · A9.1, A9.2") && !text.includes("ADDED"),
    "the last athlos resolves it",
  );
  assert.ok(text.includes("Stage: landed"));
});

test("land_counts_the_athlos_of_a_scenario_tag", () => {
  const root = landProject({
    files: {
      "specs/x.spec.md": SHARED_SPEC.replace("ADDED · A9.1, A9.2", "ADDED · A9.1"),
      [`${ERGON}/1/ATHLOS.md`]: athlosText(["- [x] R1.1"]),
      [`${ERGON}/2/ATHLOS.md`]: athlosText(["- [ ] R1.2"]),
    },
  });
  const first = run(["land", "A9.1", "--apply", "--root", root]);
  assert.equal(first.code, 0);
  assert.ok(first.stdout.includes("R1 waits for A9.2"));
  const file = path.join(root, "specs/x.spec.md");
  assert.ok(fs.readFileSync(file, "utf8").includes("### R1-rule-1 — One · ADDED · A9.1"), "the marker stays");

  write(root, `${ERGON}/2/ATHLOS.md`, athlosText(["- [x] R1.2"]));
  const second = run(["land", "A9.2", "--apply", "--root", root]);
  assert.equal(second.code, 0);
  assert.ok(!second.stdout.includes("nothing to land"));
  const text = fs.readFileSync(file, "utf8");
  assert.ok(
    text.includes("### R1-rule-1 — One · A9.1") && !text.includes("ADDED"),
    "the scenario's athlos resolves it",
  );
  assert.ok(text.includes("Stage: landed"));
});

const DELTA_REMOVING = `# Delta — a removal

> **Stage: accepted.** Delta of: [x](x.spec.md).

### R3-rule-3 — Three · REMOVED (the old rule) · A9.3

The check SHALL NOT do three.

- **R3.1 — the absence.** GIVEN a · WHEN b · THEN c. Test: \`unit ${GOOD_TEST}\`.

| Athlos | Requirements |
|---|---|
| A9.3 the delta athlos | R3 |
`;

/** @returns {string} a project that lands the removing delta as A9.3 */
function removingProject() {
  return landProject({
    athloses: ["A9.1", "A9.2", "A9.3"],
    files: {
      "specs/x.spec.md": landedSpec(),
      "specs/x.A9.3.delta.spec.md": DELTA_REMOVING,
      [`${ERGON}/3/ATHLOS.md`]: athlosText(["- [x] R3.1", "- [x] write the doc"]),
    },
  });
}

test("land_removed_drops_steps", () => {
  const root = removingProject();
  applyLanding(root, TEXTS, "A9.3");
  const merged = parseSpec("x.spec.md", fs.readFileSync(path.join(root, "specs/x.spec.md"), "utf8"));
  assert.deepEqual(
    merged.requirements.map((item) => item.number),
    [1, 2],
  );
  assert.deepEqual(stepsOf(root, 3), ["- [x] write the doc"], "its step R3.1 is gone, the free-text step stays");
  assert.deepEqual(stepsOf(root, 1), ["- [x] R1.1"], "the step of the old R3 in A9.1's file goes with it");
  assert.deepEqual(errors(check(root, TEXTS)), []);
});

test("land_removes_only_the_dropped_step_lines", () => {
  const root = landProject();
  const file = path.join(root, ERGON, "1/ATHLOS.md");
  const original = `${athlosText(["- [x] R1.1", "- [x] R3.1"])}\n## Notes\n\nA note that is not a step: R3.1 stays here.\n`;
  fs.writeFileSync(file, original);
  applyLanding(root, TEXTS, "A9.1");
  assert.equal(fs.readFileSync(file, "utf8"), original.replace("- [x] R3.1\n", ""));
});

test("land_writes_through_one_atomic_write", () => {
  const root = removingProject();
  const file = path.join(root, "specs/x.spec.md");
  const before = fs.readFileSync(file, "utf8");
  /** @type {string[][]} */
  const writes = [];
  assert.throws(
    () =>
      applyLanding(root, TEXTS, "A9.3", {
        writeFiles: (/** @type {readonly (readonly [string, string])[]} */ files) => {
          writes.push(files.map(([name]) => path.basename(name)));
          throw new Error("disk full");
        },
      }),
    /disk full/u,
  );
  assert.deepEqual(writes[0], ["x.spec.md", "ATHLOS.md", "ATHLOS.md"]);
  assert.equal(fs.readFileSync(file, "utf8"), before, "a failed write leaves the file");
  assert.ok(fs.existsSync(path.join(root, "specs/x.A9.3.delta.spec.md")), "the delta stays when the write failed");
});

test("land_keeps_a_heading_that_is_not_a_requirement", () => {
  const notes = "### Notes\n\nA note that outlives R3.\n\n";
  const text = LAND_SPEC.replace("| Athlos | Requirements |", `${notes}| Athlos | Requirements |`);
  const root = landProject({ files: { "specs/x.spec.md": text } });
  applyLanding(root, TEXTS, "A9.1");
  const after = fs.readFileSync(path.join(root, "specs/x.spec.md"), "utf8");
  assert.ok(after.includes("A note that outlives R3.") && after.includes("### Notes"));
});

test("land_delta_modified_and_removed", () => {
  const delta = `# Delta — change and remove

> **Stage: accepted.** Delta of: [x](x.spec.md).

### R2-rule-2 — Two changed · MODIFIED (other.spec R5: the old sentence) · A9.3

The check SHALL do two differently.

- **R2.1 — second.** GIVEN a · WHEN b · THEN c. Test: \`unit ${GOOD_TEST}\`.

### R3-rule-3 — Three · REMOVED (the old rule) · A9.3

The check SHALL NOT do three.

- **R3.1 — the absence.** GIVEN a · WHEN b · THEN c. Test: \`unit ${GOOD_TEST}\`.

| Athlos | Requirements |
|---|---|
| A9.3 the delta athlos | R2, R3 |
`;
  const root = landProject({
    athloses: ["A9.1", "A9.2", "A9.3"],
    files: {
      "specs/x.spec.md": landedSpec(),
      "specs/x.A9.3.delta.spec.md": delta,
      [`${ERGON}/2/ATHLOS.md`]: athlosText(["- [x] a free step"]),
      [`${ERGON}/3/ATHLOS.md`]: athlosText(["- [x] R2.1", "- [x] R3.1"]),
    },
  });
  const done = run(["land", "A9.3", "--apply", "--root", root]);
  assert.equal(done.code, 0);
  assert.ok(done.stdout.includes("R2: MODIFIED") && done.stdout.includes("R3: REMOVED"));
  assert.ok(done.stdout.includes("change this at its owner — other.spec R5: the old sentence"));
  assert.ok(done.stdout.includes("change this at its owner — the old rule"));
  const merged = fs.readFileSync(path.join(root, "specs/x.spec.md"), "utf8");
  assert.ok(merged.includes("The check SHALL do two differently.") && !merged.includes("The check SHALL do two.\n"));
  assert.ok(!merged.includes("### R3"));
  assert.ok(!fs.existsSync(path.join(root, "specs/x.A9.3.delta.spec.md")));
  assert.deepEqual(errors(check(root, TEXTS)), []);
});

test("land_modified_in_the_same_specification_has_no_follow_line", () => {
  const text = LAND_SPEC.replace("(other.spec R5: the old sentence)", "(x.spec R2: the old sentence)");
  const root = landProject({ files: { "specs/x.spec.md": text } });
  const same = planLanding(root, TEXTS, "A9.2");
  assert.deepEqual(
    same.lines.filter((line) => line.includes("change this at its owner")),
    [],
  );
  const other = planLanding(landProject(), TEXTS, "A9.2");
  assert.equal(other.lines.filter((line) => line.includes("change this at its owner")).length, 1);
});

// the ground survives landing (A89.4, R14) ---------------------------------------------

const GROUND = "ADR 0034/D17";

test("land_keeps_ground", () => {
  const root = landProject({ files: { "specs/x.spec.md": LAND_SPEC.replace("ADDED (D-X (a))", `ADDED (${GROUND})`) } });
  applyLanding(root, TEXTS, "A9.1");
  const text = fs.readFileSync(path.join(root, "specs/x.spec.md"), "utf8");
  assert.ok(text.includes(`### R1-rule-1 — One · ground ${GROUND} · A9.1\n`));
  assert.ok(!text.includes("ADDED"));
  assert.deepEqual(errors(check(root, TEXTS)), [], "the landed line is no marker for the check");
});

test("landed_ground_is_no_marker", () => {
  const body = LANDED_BODY.replace("One · A9.1", `One · ground ${GROUND} · A9.1`);
  const found = check(project({ specs: { "a.spec.md": specText(body, { stage: "landed" }) } }), TEXTS);
  assert.deepEqual(withRule(found, "landed-marker"), []);
  assert.deepEqual(errors(found), []);
  const [requirement] = parseSpec("a.spec.md", body).requirements;
  assert.deepEqual(
    [requirement.marker, requirement.ground, requirement.groups, requirement.title],
    ["", GROUND, [["A9.1"]], "One"],
  );
});

// the drift of landed tests (A89.4, R12) ------------------------------------------------

const driftSpec = (/** @type {string} */ marker) => `# Specification — drift

> **Stage: accepted.** Design: none.

### R2-rule-2 — Two${marker} · A9.1

The check SHALL do two.

- **R2.1 — second.** GIVEN a · WHEN b · THEN c. Test: \`unit tests/test_x.py::test_a\`.

| Athlos | Requirements |
|---|---|
| A9.1 the athlos | R2 |
`;
const DRIFT_TESTS = "def test_a():\n    assert 1\n\n\ndef test_b():\n    assert 2\n";

/**
 * @param {string} root
 * @param {...string} args
 * @returns {string}
 */
function git(root, ...args) {
  const identity = ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"];
  return execFileSync("git", [...identity, ...args], { cwd: root, encoding: "utf8" }).trim();
}

/**
 * A repository whose first commit holds a landed `R2` naming `test_a`; the job branch is checked out.
 * @param {string} [branch]
 * @param {string} [tests]
 * @returns {string}
 */
function driftProject(branch = "_aitna/A9-demo.1", tests = DRIFT_TESTS) {
  const root = tempDir("akmon-spec-drift-");
  write(root, RECORD, "");
  write(root, "docs/specs/x.spec.md", driftSpec(""));
  write(root, TEST_FILE, tests);
  git(root, "init", "-q", "-b", "main");
  git(root, "add", "-A");
  git(root, "commit", "-q", "-m", "base");
  git(root, "checkout", "-q", "-b", branch);
  return root;
}

/**
 * @param {string} root
 * @param {string[]} extra
 * @returns {{code: number, stdout: string}}
 */
function driftCheck(root, extra = []) {
  const done = run(["check", "--root", root, "--base", "main", ...extra]);
  return { code: done.code, stdout: done.stdout };
}

test("drift_without_marker", () => {
  const root = driftProject();
  assert.equal(driftCheck(root).code, 0, "nothing changed, nothing drifts");
  write(root, TEST_FILE, DRIFT_TESTS.replace("assert 1", "assert 1 + 0"));
  const { code, stdout } = driftCheck(root);
  assert.equal(code, 1);
  const lines = stdout.split("\n").filter((line) => line.includes("spec.drift"));
  assert.equal(lines.length, 1);
  assert.ok(lines[0].includes("R2") && lines[0].includes(`${TEST_FILE}::test_a`));
  assert.ok(lines[0].includes("MODIFIED") && lines[0].includes("A9.1"), "the fix names the marker and the athlos");
  write(root, TEST_FILE, ""); // a deleted test is drift too
  assert.ok(driftCheck(root).stdout.includes("spec.drift"));
});

test("drift_with_marker", () => {
  const root = driftProject();
  write(root, TEST_FILE, DRIFT_TESTS.replace("assert 1", "assert 1 + 0"));
  const marked = driftSpec(" · MODIFIED (the old rule)");
  write(root, "docs/specs/x.spec.md", marked);
  const { code, stdout } = driftCheck(root);
  assert.deepEqual([code, stdout.includes("spec.drift")], [0, false], stdout);
  write(root, "docs/specs/x.spec.md", marked.replace("· A9.1", "· A9.2").replace("| A9.1 the", "| A9.2 the"));
  assert.ok(driftCheck(root).stdout.includes("spec.drift"), "a marker of another athlos is no excuse");
});

test("drift_function_scoped", () => {
  const root = driftProject();
  write(root, TEST_FILE, DRIFT_TESTS.replace("assert 2", "assert 2 + 0"));
  const { code, stdout } = driftCheck(root);
  assert.deepEqual([code, stdout.includes("spec.drift")], [0, false], stdout);
  assert.equal(run(["check", "--root", root, "--base"]).code, 0, "the default base is the merge base");
  assert.equal(readBase(root, TEXTS, "").athlos, "A9.1");
});

const SHAPED_TESTS = `import pytest


@pytest.mark.parametrize(
    "value",
    [1, 2],
)
def test_a(
    value,
):
    text = """
first
"""
    assert value


def test_b():
    assert 2
`;

test("drift_reads_a_python_function_as_ast_does", () => {
  // A decorator over several lines, a signature closed at column 0 and a string whose text starts at column 0 all
  // belong to the function, as Python's \`ast\` reads them; a neighbour's edit still is no drift.
  /** @type {[string, string, boolean][]} */
  const edits = [
    ["[1, 2]", "[1, 2, 3]", true],
    ["assert value", "assert value or True", true],
    ["first", "second", true],
    ["assert 2", "assert 2 + 0", false],
  ];
  for (const [from, to, drifts] of edits) {
    const root = driftProject("_aitna/A9-demo.1", SHAPED_TESTS);
    write(root, TEST_FILE, SHAPED_TESTS.replace(from, to));
    assert.equal(driftCheck(root).stdout.includes("spec.drift"), drifts, `${from} -> ${to}`);
  }
});

// the pack of an athlos (A89.4, R10, R11) -----------------------------------------------

const JOB = "_aitna/A9-demo.1";
const SPEC_FILE = "docs/specs/x.spec.md";
const DELTA_FILE = "docs/specs/x.A9.1.delta.spec.md";
const TEST_BODY = "def test_a():\n    pass\n";

/**
 * @param {number} number
 * @param {string} marker
 * @param {string} [sentence]
 * @returns {string}
 */
function requirementBlock(number, marker, sentence = "The check SHALL do it") {
  const tail = marker ? ` · ${marker}` : "";
  return (
    `### R${number}-rule-${number} — Rule ${number}${tail} · A9.1\n\n${sentence}.\n\n` +
    `- **R${number}.1 — case.** GIVEN a · WHEN b · THEN c. Test: \`unit ${TEST_FILE}::test_a\`.\n\n`
  );
}

/**
 * @param {string[]} blocks
 * @param {string} [numbers]
 * @returns {string}
 */
function packSpec(blocks, numbers = "R1") {
  const header = "# Specification — pack\n\n> **Stage: accepted.** Design: none.\n\n";
  return `${header}${blocks.join("")}\n| Athlos | Requirements |\n|---|---|\n| A9.1 the athlos | ${numbers} |\n`;
}

/**
 * @param {string[]} blocks
 * @returns {string}
 */
function packDelta(blocks) {
  return `# Delta — pack\n\n> **Stage: accepted.** Delta of: [x](x.spec.md).\n\n${blocks.join("")}`;
}

/**
 * Write `files` (`null` deletes one) and commit them all.
 * @param {string} root
 * @param {string} message
 * @param {Record<string, string | null>} files
 */
function commit(root, message, files) {
  for (const [name, text] of Object.entries(files)) {
    if (text === null) {
      fs.rmSync(path.join(root, name));
    } else {
      write(root, name, text);
    }
  }
  git(root, "add", "-A");
  git(root, "commit", "-q", "-m", message);
}

/**
 * A repository whose `main` holds `baseSpec`, with the job branch checked out from it.
 * @param {string} baseSpec
 * @returns {string}
 */
function packRepo(baseSpec) {
  const root = tempDir("akmon-spec-pack-");
  git(root, "init", "-q", "-b", "main");
  commit(root, "base", { "_aitna/.akmon.toml": "", [SPEC_FILE]: baseSpec, [TEST_FILE]: TEST_BODY });
  git(root, "checkout", "-q", "-b", JOB);
  return root;
}

const LANDED_BASE = packSpec([requirementBlock(1, "")]);

/**
 * The job branch: a delta adding R2, then the commit that lands it into the specification.
 * @param {string} root
 */
function landedBranch(root) {
  commit(root, "A9.1: work", { [DELTA_FILE]: packDelta([requirementBlock(2, "ADDED (D-X (a))")]) });
  const landed = packSpec([requirementBlock(1, ""), requirementBlock(2, "ground D-X (a)")], "R1, R2");
  commit(root, "A9.1: land x", { [SPEC_FILE]: landed, [DELTA_FILE]: null });
}

/** @param {string} root */
const packed = (root) => pack(root, TEXTS, "A9.1", "main");
/** @param {ReturnType<typeof pack>} result */
const packErrors = (result) => result.findings.filter((item) => item.severity === "error");

test("unlanded_athlos_refused", () => {
  const root = packRepo(LANDED_BASE);
  commit(root, "A9.1: work", {
    [SPEC_FILE]: packSpec([requirementBlock(1, ""), requirementBlock(4, "ADDED (D-X (a))")]),
  });
  const result = packed(root);
  const found = result.findings.filter((item) => item.code === "spec.pack-unlanded");
  assert.equal(found.length, 1);
  assert.ok(found[0].message.includes("R4"));
  assert.ok(found[0].fix.includes("spec land A9.1"));
  assert.equal(exitCode([...result.findings]), 1);
  commit(root, "A9.1: delta", { [DELTA_FILE]: packDelta([requirementBlock(5, "ADDED")]) });
  const left = packed(root).findings.filter((item) => item.code === "spec.pack-delta-left");
  assert.deepEqual(
    left.map((item) => item.target),
    [DELTA_FILE],
  );
});

test("change_after_landing_fixed_forward", () => {
  const root = packRepo(LANDED_BASE);
  landedBranch(root);
  assert.deepEqual(packErrors(packed(root)), []);
  commit(root, "fix the test", { [TEST_FILE]: `${TEST_BODY}\n\ndef test_extra():\n    pass\n` });
  const found = packed(root).findings.filter((item) => item.code === "spec.pack-contract-after");
  assert.equal(found.length, 1);
  assert.ok(found[0].message.includes(TEST_FILE));
  assert.ok(found[0].fix.includes("MODIFIED") && found[0].fix.includes("spec land A9.1"));
  for (const word of ["reset", "rebase", "amend"]) {
    assert.ok(!(found[0].message + found[0].fix).toLowerCase().includes(word), word);
  }
});

test("ordinary_commits_after_landing_pass", () => {
  const root = packRepo(LANDED_BASE);
  landedBranch(root);
  git(root, "checkout", "-q", "main");
  commit(root, "the target moves", { "docs/other.md": "other\n" });
  git(root, "checkout", "-q", JOB);
  git(root, "merge", "-q", "--no-ff", "-m", "merge main", "main");
  commit(root, "ordinary", { "README.md": "readme\n" });
  assert.deepEqual(packErrors(packed(root)), []);
  assert.equal(run(["pack", "A9.1", "--root", root, "--target", "main"]).code, 0);
});

test("stale_target_named", () => {
  const root = packRepo(LANDED_BASE);
  landedBranch(root);
  git(root, "checkout", "-q", "main");
  commit(root, "the target moves", { "docs/other.md": "other\n" });
  git(root, "checkout", "-q", JOB);
  const found = packed(root).findings.filter((item) => item.code === "spec.pack-target-stale");
  assert.equal(found.length, 1);
  assert.ok(found[0].message.includes("main") && found[0].fix.includes("merge"));
});

/**
 * The carried texts of a pack by `path|merge base | as reviewed | head`.
 * @param {readonly string[]} lines
 * @returns {Map<string, string>}
 */
function sections(lines) {
  /** @type {Map<string, string[]>} */
  const found = new Map();
  let key = null;
  for (const line of lines) {
    const match = /^=== (\S+) \[(merge base|as reviewed|head)[^\]]*\] ===$/u.exec(line);
    if (match !== null) {
      key = `${match[1]}|${match[2]}`;
      found.set(key, []);
    } else if (key !== null) {
      found.get(key)?.push(line);
    }
  }
  return new Map([...found].map(([name, text]) => [name, text.join("\n")]));
}

test("three_texts", () => {
  const root = packRepo(LANDED_BASE);
  landedBranch(root);
  const texts = sections(packed(root).lines);
  const at = (/** @type {string} */ file, /** @type {string} */ label) => texts.get(`${file}|${label}`) ?? "";
  assert.ok(!at(SPEC_FILE, "merge base").includes("R2"), "the merge base holds no R2");
  assert.ok(at(DELTA_FILE, "merge base").includes("(absent)"));
  assert.ok(!at(SPEC_FILE, "as reviewed").includes("R2"), "the specification as reviewed holds the delta apart");
  assert.ok(at(DELTA_FILE, "as reviewed").includes("Delta of: [x](x.spec.md)"), "the delta as reviewed is carried");
  assert.ok(at(SPEC_FILE, "head").includes("ground D-X (a)"), "the head holds the landed specification");
  assert.ok(at(DELTA_FILE, "head").includes("(absent)"), "the delta is gone at the head");
});

test("findings_against_target", () => {
  const root = packRepo(packSpec([requirementBlock(1, ""), requirementBlock(2, "", "The check SHALL do two")]));
  commit(root, "A9.1: work", {
    [DELTA_FILE]: packDelta([
      requirementBlock(2, "MODIFIED (The check SHALL do two)", "The check SHALL do twice"),
      requirementBlock(7, "ADDED (D-X (a))"),
    ]),
  });
  const landed = packSpec(
    [
      requirementBlock(1, ""),
      requirementBlock(2, "", "The check SHALL do twice"),
      requirementBlock(7, "ground D-X (a)"),
    ],
    "R1, R2, R7",
  );
  commit(root, "A9.1: land x", { [SPEC_FILE]: landed, [DELTA_FILE]: null });
  git(root, "checkout", "-q", "main");
  const moved = packSpec(
    [
      requirementBlock(1, ""),
      requirementBlock(2, "", "The check SHALL do many"),
      requirementBlock(7, "", "The target holds R7"),
    ],
    "R1, R2, R7",
  );
  commit(root, "the target moves", { [SPEC_FILE]: moved });
  git(root, "checkout", "-q", JOB);
  const found = new Map(packed(root).findings.map((item) => [item.code, item]));
  assert.ok(found.get("spec.pack-quote-moved")?.message.includes("R2"));
  assert.ok(found.get("spec.pack-number-held")?.message.includes("R7"));
  assert.ok(found.get("spec.pack-number-held")?.fix.includes("R8"), "it names the next free number");
});

test("branch_edit_of_a_held_requirement_is_no_new_number", () => {
  // A89.5: a branch that rewrites the heading of an ADDED requirement the merge base and the target hold alike
  // (naming it, R15.7) adds no number; only a number the target holds differently is pack-number-held
  const unnamed = requirementBlock(1, "ADDED (D-X (a))").replace("### R1-rule-1 —", "### R1 —");
  const root = packRepo(packSpec([unnamed]));
  commit(root, "A9.1: work", { [SPEC_FILE]: packSpec([requirementBlock(1, "ADDED (D-X (a))")]) });
  commit(root, "A9.1: land x", { [SPEC_FILE]: packSpec([requirementBlock(1, "ground D-X (a)")]) });
  const codes = (/** @type {string} */ at) => packed(at).findings.map((item) => item.code);
  assert.ok(!codes(root).includes("spec.pack-number-held"));
  git(root, "checkout", "-q", "main");
  commit(root, "the target moves R1", { [SPEC_FILE]: packSpec([unnamed.replace("SHALL do it", "SHALL do more")]) });
  git(root, "checkout", "-q", JOB);
  assert.ok(codes(root).includes("spec.pack-number-held"), "a number the target changed since the base still clashes");
});

// the target branch (D-A89-4-TARGET): --target, the record's key, the remote's HEAD, the local fallback ---------

/**
 * `main` and `develop` each hold a commit the checked-out job branch lacks, so a pack names its target.
 * @param {string} root
 */
function twoMovedTargets(root) {
  git(root, "checkout", "-q", "main");
  commit(root, "main moves", { "docs/main.md": "main\n" });
  git(root, "checkout", "-q", "-b", "develop", "main~1");
  commit(root, "develop moves", { "docs/develop.md": "develop\n" });
  git(root, "checkout", "-q", JOB);
}

/**
 * A bare repository as `origin` (a file remote, no network), whose HEAD is `head`.
 * @param {string} root
 * @param {string} head
 */
function addOrigin(root, head) {
  const bare = tempDir("akmon-spec-origin-");
  git(bare, "init", "-q", "--bare", ".");
  git(root, "remote", "add", "origin", bare);
  git(root, "push", "-q", "origin", "main", "develop");
  git(bare, "symbolic-ref", "HEAD", `refs/heads/${head}`);
}

/**
 * The branch the `pack-target-stale` finding of `pack A9.1 ...options` names; `null` when it is not raised.
 * @param {string} root
 * @param {...string} options
 * @returns {{code: number, stale: string | null, stdout: string}}
 */
function targeted(root, ...options) {
  const done = run(["pack", "A9.1", "--root", root, ...options]);
  const line = done.stdout.split("\n").find((item) => item.includes("spec.pack-target-stale")) ?? "";
  return { code: done.code, stale: /target branch (\S+) is not/u.exec(line)?.[1] ?? null, stdout: done.stdout };
}

/**
 * @param {string} root
 * @param {string} text
 */
function writeRecord(root, text) {
  fs.writeFileSync(path.join(root, "_aitna", ".akmon.toml"), text);
}

test("target_option_wins", () => {
  const root = packRepo(LANDED_BASE);
  twoMovedTargets(root);
  addOrigin(root, "main");
  writeRecord(root, '[git]\ndefault_branch = "main"\n');
  assert.equal(targeted(root, "--target", "develop").stale, "develop");
});

test("target_key_wins_over_the_remote", () => {
  const root = packRepo(LANDED_BASE);
  twoMovedTargets(root);
  addOrigin(root, "main");
  writeRecord(root, '[git]\ndefault_branch = "develop"\n');
  assert.equal(targeted(root).stale, "develop");
});

test("target_is_the_remotes_head", () => {
  const root = packRepo(LANDED_BASE);
  twoMovedTargets(root);
  addOrigin(root, "develop");
  assert.equal(targeted(root).stale, "develop");
});

test("target_falls_back_to_the_local_origin_head", () => {
  const root = packRepo(LANDED_BASE);
  twoMovedTargets(root);
  addOrigin(root, "main");
  git(root, "remote", "set-head", "origin", "develop");
  git(root, "remote", "set-url", "origin", path.join(tempDir("akmon-spec-gone-"), "gone.git")); // unreachable
  assert.equal(targeted(root).stale, "develop");
});

for (const [names, expected] of /** @type {[string[], string][]} */ ([
  [["develop", "main"], "develop"],
  [["main"], "main"],
  [["master"], "master"],
])) {
  test(`target_falls_back_to_the_first_local_default_${expected}_of_${names.join("_")}`, () => {
    const root = packRepo(LANDED_BASE);
    git(root, "branch", "-m", "main", "trunk");
    for (const name of names) {
      git(root, "branch", name, "trunk");
      git(root, "checkout", "-q", name);
      commit(root, `${name} moves`, { [`docs/${name}.md`]: "x\n" });
    }
    git(root, "checkout", "-q", JOB);
    assert.equal(targeted(root).stale, expected);
  });
}

test("no_target_names_its_fix", () => {
  const root = packRepo(LANDED_BASE);
  git(root, "branch", "-m", "main", "trunk");
  const done = targeted(root);
  assert.equal(done.code, 2);
  assert.ok(done.stdout.includes("[git] default_branch") && done.stdout.includes("--target"));
});

test("target_key_is_read_strictly", () => {
  const root = packRepo(LANDED_BASE);
  writeRecord(root, "[git]\ndefault_branch = 3\n");
  const done = targeted(root);
  assert.equal(done.code, 2);
  assert.ok(done.stdout.includes("default_branch"));
});

// the ground's stage (A89.4, R13) ------------------------------------------------------

const ADR_PARTIAL = "# 0099 — a decision\n\n- **Status:** Accepted for **D01**. The owner answered in session.\n";
const ADR_ALL = "# 0098 — another\n\n- **Status:** Accepted\n";
const ADR_PROPOSED = "# 0097 — a third\n\n- **Status:** Proposed\n";

/**
 * @param {string} ground
 * @param {string} [stage]
 * @returns {Record<string, string>}
 */
function grounded(ground, stage = "accepted") {
  return { "a.spec.md": specText(DEFAULT_BODY.replace("ADDED (D-X (a))", `ADDED (${ground})`), { stage }) };
}

test("ground_block_accepted", () => {
  const adrs = {
    "docs/adr/0099-x.md": ADR_PARTIAL,
    "docs/adr/0098-y.md": ADR_ALL,
    "docs/adr/0097-z.md": ADR_PROPOSED,
  };
  const found = check(project({ specs: grounded("ADR 0099/D02"), files: adrs }), TEXTS);
  const [finding, ...rest] = withRule(found, "ground-block");
  assert.equal(rest.length, 0);
  assert.ok(finding.message.includes("ADR 0099/D02") && finding.message.includes("R1"));
  assert.ok(finding.fix.includes("docs/adr/0099-x.md"));
  assert.equal(exitCode(found), 1);
  for (const ground of ["ADR 0099/D01", "ADR 0098/D07", "D-X (a)"]) {
    assert.deepEqual(
      withRule(check(project({ specs: grounded(ground), files: adrs }), TEXTS), "ground-block"),
      [],
      ground,
    );
  }
  for (const ground of ["ADR 0097/D01", "ADR 0096/D01"]) {
    const refused = check(project({ specs: grounded(ground), files: adrs }), TEXTS);
    assert.equal(withRule(refused, "ground-block").length, 1, ground);
  }
  const body = LANDED_BODY.replace("One · A9.1", "One · ground ADR 0099/D02 · A9.1");
  const landed = check(project({ specs: { "a.spec.md": specText(body, { stage: "landed" }) }, files: adrs }), TEXTS);
  assert.equal(withRule(landed, "ground-block").length, 1, "a landed specification keeps its ground's stage too");
});

test("ground_block_proposed_spec", () => {
  const adrs = { "docs/adr/0099-x.md": ADR_PARTIAL };
  const found = check(project({ specs: grounded("ADR 0099/D02", "proposed"), files: adrs }), TEXTS);
  assert.deepEqual(withRule(found, "ground-block"), []);
  const bare = check(project({ specs: grounded("ADR 0099/D02") }), TEXTS);
  assert.deepEqual(withRule(bare, "ground-block"), [], "no docs/adr folder, no ADR to read");
});

// leftovers of the A89.2 review (A89.4) ---------------------------------------------------

test("show_ambiguous_says_several_specifications", () => {
  const specs = { "a.spec.md": specText(), "b.spec.md": specText(), "c.spec.md": specText() };
  const root = project({ specs, steps: { "A9.1": ["- [ ] R1.1"] } });
  const [state] = show(root, TEXTS, "A9.1");
  assert.equal(state.state, "failing");
  assert.ok(state.reason.includes("several specifications"));
  assert.ok(state.reason.includes("a.spec#R1.1") && state.reason.includes("c.spec#R1.1"));
});

test("table_missing_names_the_first_athlos_by_number", () => {
  const body = `${DEFAULT_BODY.replace("· A9.1", "· A10.1")}- **R1.2 — second.** Test: \`unit ${GOOD_TEST}\`. · A9.1\n`;
  const found = check(project({ specs: { "a.spec.md": specText(body, { table: null }) } }), TEXTS);
  const [finding] = withRule(found, "table-missing");
  assert.ok(finding.fix.includes("A9.1") && !finding.fix.includes("A10.1"));
});

test("show_test_nested_parameter_id", () => {
  const root = project();
  assert.ok(showTest(root, `${GOOD_TEST}[x[1]]`, TEXTS).length > 0);
  assert.ok(showTest(root, `${GOOD_TEST}[a-[b]-c]`, TEXTS).length > 0);
});

test("land_with_test_option_is_unrecognized", () => {
  const stopped = run(["land", "A9.1", "--test", "x"]);
  assert.equal(stopped.code, 2);
  assert.ok(stopped.stderr.includes("unrecognized arguments: --test x"), stopped.stderr);
  assert.ok(!stopped.stderr.includes("A9.1"), "the athlos is no stray argument");
});

test("park_imports_the_leaf_and_spec_re_exports_it", () => {
  for (const name of ["parseSpec", "specFiles", "unacceptedSpecs", "SpecError", "specTexts", "scenarioId"]) {
    assert.equal(/** @type {any} */ (tool)[name], /** @type {any} */ (leaf)[name], `spec re-exports ${name}`);
  }
  const imports = (/** @type {string} */ file) =>
    [
      ...fs
        .readFileSync(path.join(AKMON, "js", "tools", file), "utf8")
        .matchAll(/^\s*\} from "([^"]+)";|^import .* from "([^"]+)";/gmu),
    ].map((match) => match[1] ?? match[2]);
  assert.ok(imports("park/park.mjs").includes("../spec_parse.mjs"), "park reads the specification through the leaf");
  assert.ok(!imports("park/park.mjs").includes("../spec.mjs"), "park does not import the tool: no import cycle");
  assert.deepEqual(
    imports("spec_parse.mjs").filter((specifier) => /park|spec\.mjs/u.test(specifier)),
    [],
    "the leaf imports neither park nor the tool",
  );
});

// R15 the short name (A89.5) ------------------------------------------------------------------------

/**
 * `x.spec.md`: R1 named `does-one` and R2 named `keeps-ground`, with three scenarios, tagged A9.1.
 * @param {string} [stage]
 * @returns {string}
 */
function namedX(stage = "accepted") {
  const body =
    `### R1-does-one — One · ADDED (D-X (a)) · A9.1\n\nThe check SHALL do one.\n\n` +
    `- **R1.1 — first.** Test: \`unit ${GOOD_TEST}\`.\n\n` +
    `### R2-keeps-ground — Title · ADDED (D-X (a)) · A9.1\n\nThe check SHALL keep it.\n\n` +
    `- **R2.1 — first.** Test: \`unit ${GOOD_TEST}\`.\n` +
    `- **R2.2 — second.** Test: \`unit ${GOOD_TEST}\`.\n` +
    `- **R2.3 — third.** Test: \`unit ${GOOD_TEST}\`.\n`;
  return specText(body, { stage, table: "| A9.1 the athlos | R1, R2 |" });
}

test("requirement_needs_name", () => {
  // R15.1: a heading without a name fails, its fix naming the form `### R2-<name> — Title`.
  const body =
    `### R2 — Title · ADDED (ADR 0034/D17) · A9.1\n\nThe check SHALL do two.\n\n` +
    `- **R2.1 — first.** Test: \`unit ${GOOD_TEST}\`.\n`;
  const table = "| A9.1 the athlos | R2 |";
  const found = check(project({ specs: { "x.spec.md": specText(body, { table }) } }), TEXTS);
  const [finding, ...rest] = withRule(found, "name-missing");
  assert.equal(rest.length, 0);
  assert.equal(finding.severity, "error");
  assert.equal(finding.target, "docs/specs/x.spec.md:5");
  assert.ok(finding.fix.includes("### R2-<name> — Title"));
  assert.equal(exitCode(found), 1);
  // a name that is not 2 to 4 lowercase words joined by - fails too, and a good one passes
  for (const name of ["Keeps-Ground", "keeps", "a-b-c-d-e", "2nd-rule"]) {
    const wrong = specText(body.replace("### R2 —", `### R2-${name} —`), { table });
    const [bad] = withRule(check(project({ specs: { "x.spec.md": wrong } }), TEXTS), "name-form");
    assert.ok(bad.message.includes(name), name);
  }
  const named = specText(body.replace("### R2 —", "### R2-keeps-ground —"), { table });
  assert.deepEqual(errors(check(project({ specs: { "x.spec.md": named } }), TEXTS)), []);
});

test("requirement_name_unique", () => {
  // R15.2: a name two requirements of one specification and its delta files carry fails, naming both.
  const base = specText(
    `### R2-keeps-ground — Two · A9.2\n\nThe check SHALL do two.\n\n- **R2.1 — case.** Test: \`unit ${GOOD_TEST}\`.\n`,
    { stage: "landed", table: "| A9.2 the athlos | R2 |" },
  );
  const delta = deltaText(
    `### R5-keeps-ground — Five · ADDED · A9.1\n\nThe check SHALL do five.\n\n- **R5.1 — case.** Test: \`unit ${GOOD_TEST}\`.\n`,
  );
  const found = check(project({ specs: { "x.spec.md": base, "x.A9.1.delta.spec.md": delta } }), TEXTS);
  const [finding, ...rest] = withRule(found, "requirement-name-twice");
  assert.equal(rest.length, 0);
  for (const piece of ["keeps-ground", "docs/specs/x.spec.md", "docs/specs/x.A9.1.delta.spec.md", "R2", "R5"]) {
    assert.ok(finding.message.includes(piece), piece);
  }
  assert.equal(exitCode(found), 1);
  // a MODIFIED requirement keeps its number's name: no clash
  const modified = deltaText(
    `### R2-keeps-ground — Two again · MODIFIED (it says more) · A9.1\n\nThe check SHALL do two.\n\n- **R2.1 — case.** Test: \`unit ${GOOD_TEST}\`.\n`,
  );
  const kept = check(project({ specs: { "x.spec.md": base, "x.A9.1.delta.spec.md": modified } }), TEXTS);
  assert.deepEqual(withRule(kept, "requirement-name-twice"), []);
  // two in one file
  const twice = specText(
    `### R1-keeps-ground — One · ADDED (D-X (a)) · A9.1\n\nThe check SHALL do one.\n\n- **R1.1 — case.** Test: \`unit ${GOOD_TEST}\`.\n\n` +
      `### R2-keeps-ground — Two · ADDED (D-X (a)) · A9.1\n\nThe check SHALL do two.\n\n- **R2.1 — case.** Test: \`unit ${GOOD_TEST}\`.\n`,
    { table: "| A9.1 the athlos | R1, R2 |" },
  );
  const [again] = withRule(check(project({ specs: { "x.spec.md": twice } }), TEXTS), "requirement-name-twice");
  assert.equal(again.target, "docs/specs/x.spec.md:11");
});

test("citation_name_matches", () => {
  // R15.3: a citation with the wrong name fails; compounds, code, examples and archives do not.
  const design = [
    "# A design",
    "",
    "It rests on x#R2-old-name.", // line 3: wrong
    "The x#R2-keeps-ground-related rule and x#R2-keeps-ground and x.spec#R2.1-keeps-ground pass.",
    "In a span `x#R2-old-name` it is an example.",
    "```\nx#R2-old-name\n```",
    "A scenario x#R2.3-old-name fails too.", // line 9: wrong
    "A bare x#R2 is a number only.",
    "Another y#R2-keeps-ground is a citation of no specification.", // line 11: warning
    "",
  ].join("\n");
  const files = {
    "docs/design/a.md": design,
    "_aitna/reviews/old.md": "# Old review\n\nIt cited x#R2-old-name.\n",
    "_aitna/experiments/e1.md": "# Results\n\nx#R2-old-name\n",
  };
  const found = check(project({ specs: { "x.spec.md": namedX() }, files }), TEXTS);
  const wrong = withRule(found, "citation-name");
  assert.deepEqual(
    wrong.map((item) => item.target),
    ["docs/design/a.md:3", "docs/design/a.md:9"],
  );
  assert.ok(wrong[0].fix.includes("x#R2-keeps-ground"));
  assert.ok(wrong[1].fix.includes("x#R2.3-keeps-ground"));
  assert.ok(wrong.every((item) => item.severity === "error"));
  const [unknown, ...rest] = withRule(found, "citation-unknown");
  assert.equal(rest.length, 0);
  assert.equal(unknown.severity, "warn");
  assert.equal(unknown.target, "docs/design/a.md:11");
  assert.ok(unknown.message.includes("y#R2-keeps-ground"));
});

test("step_name_checked", () => {
  // R15.5: a step's name is checked, a bare step stays valid.
  const steps = { "A9.1": ["- [x] R1.1", "- [x] R2.1-keeps-ground", "- [x] R2.2", "- [ ] R2.3-old-name"] };
  const found = check(project({ specs: { "x.spec.md": namedX() }, steps }), TEXTS);
  const [finding, ...rest] = withRule(found, "step-name");
  assert.equal(rest.length, 0);
  assert.ok(finding.target.endsWith("ATHLOS.md:12"), finding.target);
  assert.ok(finding.message.includes("R2.3-old-name"));
  assert.ok(finding.fix.includes("R2.3-keeps-ground"));
  assert.deepEqual(withRule(found, "step-unknown"), []);
  assert.deepEqual(withRule(found, "step-missing"), []);
  assert.deepEqual(
    errors(found).map((item) => item.code),
    ["spec.step-name"],
  );
  const qualified = {
    "A9.1": ["- [x] R1.1", "- [x] x.spec#R2.1-keeps-ground", "- [x] R2.2", "- [ ] x.spec#R2.3-holds"],
  };
  const [other] = withRule(check(project({ specs: { "x.spec.md": namedX() }, steps: qualified }), TEXTS), "step-name");
  assert.ok(other.fix.includes("x.spec#R2.3-keeps-ground"));
});

/**
 * Every `.md` file under `root` with its bytes, by path.
 * @param {string} root
 * @returns {Record<string, string>}
 */
function markdownBytes(root) {
  /** @type {Record<string, string>} */
  const found = {};
  for (const entry of fs.readdirSync(root, { recursive: true, encoding: "utf8" })) {
    if (entry.endsWith(".md")) {
      found[entry] = fs.readFileSync(path.join(root, entry), "utf8");
    }
  }
  return found;
}

test("rename_rewrites_everywhere", () => {
  // R15.6: `spec rename x#R2 holds-ground --apply` rewrites the heading, the citation and the step.
  const steps = { "A9.1": ["- [x] R1.1", "- [x] R2.1-keeps-ground", "- [x] R2.2", "- [x] R2.3"] };
  const files = { "docs/design/a.md": "# A design\n\nIt rests on x#R2-keeps-ground and x#R2.2-keeps-ground.\n" };
  const root = project({ specs: { "x.spec.md": namedX() }, steps, files });
  git(root, "init", "-q", "-b", "main");
  git(root, "add", "-A");
  git(root, "commit", "-q", "-m", "start");
  const before = markdownBytes(root);
  const preview = run(["rename", "x#R2", "holds-ground", "--root", root]);
  assert.equal(preview.code, 0);
  assert.ok(preview.stdout.includes("docs/specs/x.spec.md"));
  assert.ok(preview.stdout.includes("docs/design/a.md"));
  assert.deepEqual(markdownBytes(root), before, "a preview writes nothing");
  assert.equal(run(["rename", "x#R2", "holds-ground", "--apply", "--root", root]).code, 0);
  const specFile = fs.readFileSync(path.join(root, "docs/specs/x.spec.md"), "utf8");
  assert.ok(specFile.includes("### R2-holds-ground — Title"));
  assert.ok(!specFile.includes("keeps-ground"));
  const designFile = fs.readFileSync(path.join(root, "docs/design/a.md"), "utf8");
  assert.ok(designFile.includes("x#R2-holds-ground and x#R2.2-holds-ground"));
  const athlosFile = fs.readFileSync(path.join(root, "_aitna/.ergon/A9-demo/1/ATHLOS.md"), "utf8");
  assert.ok(athlosFile.includes("- [x] R2.1-holds-ground"));
  assert.equal(git(root, "rev-list", "--count", "HEAD"), "1", "nothing is committed");
  assert.deepEqual(errors(check(root, TEXTS)), []);
});

test("rename_refuses", () => {
  // `rename` refuses a name of the wrong form, a name another requirement holds and an unknown requirement.
  const root = project({ specs: { "x.spec.md": namedX() } });
  for (const [target, name, said] of [
    ["x#R2", "Holds", "2 to 4 lowercase words"],
    ["x#R2", "does-one", "R1"],
    ["x#R7", "holds-ground", "R7"],
    ["y#R2", "holds-ground", "y"],
  ]) {
    assert.throws(
      () => tool.planRename(root, TEXTS, target, name),
      (error) => error instanceof tool.SpecError && error.message.includes(said),
      `${target} ${name}`,
    );
  }
});

// verify (A89.6, R16.1–R16.3) ----------------------------------------------------------------

const PASS_BODY = `### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The tool SHALL run.

- **R1.1 — pass.** Test: \`unit tests/test_x.py::test_a\`.
`;
const BOTH_BODY = `### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The tool SHALL run.

- **R1.1 — pass.** Test: \`unit tests/test_x.py::test_a\`.
- **R1.2 — fail.** Test: \`unit tests/test_x.py::test_b\`.
`;
const TWO_TESTS = "def test_a():\n    pass\n\n\ndef test_b():\n    pass\n";
// the runner: a `node` script that exits 0 for a target ending `test_a`, 1 for any other, printing a few lines
const RUNNER_MJS = `const target = process.argv[2] ?? "";
console.log("running", target);
console.log("a detail line");
process.exit(target.endsWith("test_a") ? 0 : 1);
`;

/**
 * A project with the ergon `A9-demo` and a record whose `[test].runner` is the real runner script.
 * @param {{body: string, steps: string[], runner?: string | null, files?: Record<string, string>, specs?: Record<string, string>}} options
 * @returns {string}
 */
function verifyProject({ body, steps, runner = "default", files = {}, specs }) {
  const root = tempDir("akmon-spec-verify-");
  write(root, RECORD, "");
  for (const [name, text] of Object.entries(specs ?? { "a.spec.md": specText(body) })) {
    write(root, `docs/specs/${name}`, text);
  }
  const ergon = "_aitna/.ergon/A9-demo";
  write(root, `${ergon}/PLAN.md`, planText(["A9.1"]));
  write(root, `${ergon}/1/ATHLOS.md`, athlosText(steps));
  let record = "[test]\n";
  if (runner === "default") {
    write(root, "runner.mjs", RUNNER_MJS);
    record += `runner = "node ${path.join(root, "runner.mjs")}"\n`;
  } else if (runner !== null) {
    record += `runner = ${runner}\n`;
  }
  write(root, RECORD, record);
  for (const [name, text] of Object.entries(files)) {
    write(root, name, text);
  }
  return root;
}

/**
 * A runner that counts what was handed to it and answers alike; nothing of the project runs.
 * @param {number} [returncode]
 */
function fakeRunner(returncode = 0) {
  /** @type {string[][]} */
  const calls = [];
  /** @type {(argv: readonly string[]) => import("./spec.mjs").RunResult} */
  const run = (argv) => {
    calls.push([...argv]);
    return { status: returncode, signal: null, errorCode: null, output: "out line" };
  };
  return { calls, run };
}

test("verify_runs_each_scenario", () => {
  const root = verifyProject({
    body: BOTH_BODY,
    steps: ["- [x] R1.1", "- [x] R1.2"],
    files: { [TEST_FILE]: TWO_TESTS },
  });
  const states = tool.verify(root, TEXTS, "A9.1");
  assert.deepEqual(
    states.map((item) => item.state),
    ["pass", "fail"],
  );
  const lines = tool.verifyLines(states, "A9.1", TEXTS, "A9.1-demo — the demo");
  assert.equal(lines[0], "A9.1-demo — the demo");
  assert.ok(lines.includes("R1-rule-1 — One"));
  assert.equal(lines.at(-1), "A9.1: 1 pass, 1 fail, 0 missing, 0 open, 0 not run");
  const failed = lines.find((line) => line.startsWith("R1.2:")) ?? "";
  assert.ok(failed.endsWith("fail"));
  const after = lines.slice(lines.indexOf(failed) + 1);
  assert.ok(after[0].startsWith("    node "));
  assert.ok(after[0].includes("tests/test_x.py::test_b"));
  assert.ok(after.some((line) => line.includes("running tests/test_x.py::test_b")));
  assert.equal(run(["verify", "A9.1", "--root", root]).code, 1);
});

test("verify_names_what_is_not_run", () => {
  const body = `### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The tool SHALL run.

- **R1.3 — unbuilt.** Test: \`unit tests/test_x.py::test_gone\`.
- **R1.4 — measured.** Test: \`live M1\`.
- **R1.5 — corpus.** Test: \`conf conformance/c.toml\`.
`;
  const root = verifyProject({
    body,
    steps: ["- [ ] R1.3", "- [ ] R1.4", "- [ ] R1.5", "- [ ] write the README"],
    files: {
      [TEST_FILE]: "def test_a():\n    pass\n",
      [MEASUREMENTS]: "- M1 · a probe on a named version · 2026-09 · probe\n",
      "conformance/c.toml": "id = 1\n",
    },
  });
  const fake = fakeRunner();
  const states = tool.verify(root, TEXTS, "A9.1", { run: fake.run });
  assert.deepEqual(
    states.map((item) => item.state),
    ["open", "not run", "not run", "not run"],
  );
  assert.equal(states[1].reason, "measured M1");
  assert.equal(states[2].reason, "the conformance corpus runs it");
  assert.equal(states[3].reason, "the step names no scenario");
  assert.deepEqual(fake.calls, []); // nothing is handed to the runner for them
  assert.equal(run(["verify", "A9.1", "--root", root]).code, 0);
});

test("verify_fails_without_test_or_runner", () => {
  const body = `### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The tool SHALL run.

- **R1.1 — gone.** Test: \`unit tests/test_x.py::test_gone\`.
`;
  // a checked step whose test is missing: missing with the check's reason, exit 1
  const missing = verifyProject({ body, steps: ["- [x] R1.1"], runner: null, files: { [TEST_FILE]: TWO_TESTS } });
  const [gone] = tool.verify(missing, TEXTS, "A9.1");
  assert.equal(gone.state, "missing");
  assert.ok(gone.reason.includes("test_gone"));
  assert.equal(run(["verify", "A9.1", "--root", missing]).code, 1);
  // a runner that cannot start: fail naming the program, exit 1
  const nowhere = verifyProject({
    body: PASS_BODY,
    steps: ["- [x] R1.1"],
    runner: '"no-such-program-xyz"',
    files: { [TEST_FILE]: TWO_TESTS },
  });
  const [unstarted] = tool.verify(nowhere, TEXTS, "A9.1");
  assert.equal(unstarted.state, "fail");
  assert.ok(unstarted.reason.includes("no-such-program-xyz"));
  assert.equal(run(["verify", "A9.1", "--root", nowhere]).code, 1);
  // no runner at all: exit 2, the fix naming the key and the record
  const empty = verifyProject({
    body: PASS_BODY,
    steps: ["- [x] R1.1"],
    runner: null,
    files: { [TEST_FILE]: TWO_TESTS },
  });
  const said = run(["verify", "A9.1", "--root", empty]);
  assert.equal(said.code, 2);
  assert.ok(said.stdout.includes("[test].runner"));
  assert.ok(said.stdout.includes(RECORD));
});

test("verify_timeout", () => {
  const root = verifyProject({ body: PASS_BODY, steps: ["- [x] R1.1"], files: { [TEST_FILE]: TWO_TESTS } });
  const hangs = () => ({ status: null, signal: "SIGKILL", errorCode: "ETIMEDOUT", output: "" });
  const [state] = tool.verify(root, TEXTS, "A9.1", { run: hangs });
  assert.equal(state.state, "fail");
  assert.ok(state.reason.includes("timed out"));
});

test("verify_program_not_found", () => {
  const root = verifyProject({ body: PASS_BODY, steps: ["- [x] R1.1"], files: { [TEST_FILE]: TWO_TESTS } });
  const missing = () => ({ status: null, signal: null, errorCode: "ENOENT", output: "" });
  const [state] = tool.verify(root, TEXTS, "A9.1", { run: missing });
  assert.equal(state.state, "fail");
  assert.ok(state.reason.includes("node")); // the program, argv[0], is named
  assert.ok(state.reason.includes("ENOENT")); // the symbolic errno, not the message
});

test("verify_unchecked_failure_reported_not_fatal", () => {
  const root = verifyProject({ body: BOTH_BODY, steps: ["- [ ] R1.2"], files: { [TEST_FILE]: TWO_TESTS } });
  const [state] = tool.verify(root, TEXTS, "A9.1");
  assert.equal(state.state, "fail"); // an unbuilt scenario may fail: test first
  assert.equal(run(["verify", "A9.1", "--root", root]).code, 0);
});

test("verify_argv_order", () => {
  const body = `### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The tool SHALL run.

- **R1.1 — two.** Test: \`unit tests/test_x.py::test_b\`; \`unit tests/test_y.py::test_a\`.
`;
  const root = verifyProject({
    body,
    steps: ["- [x] R1.1"],
    files: { [TEST_FILE]: TWO_TESTS, "tests/test_y.py": TWO_TESTS },
  });
  const fake = fakeRunner();
  tool.verify(root, TEXTS, "A9.1", { run: fake.run });
  assert.deepEqual(fake.calls[0].slice(-2), ["tests/test_x.py::test_b", "tests/test_y.py::test_a"]);
});

test("verify_bare_reference_joined_with_test_root", () => {
  const body = `### R1-rule-1 — One · ADDED (D-X (a)) · A9.1

The tool SHALL run.

- **R1.1 — bare.** Test: \`unit test_x.py::test_a\`.
`;
  const root = verifyProject({
    body,
    steps: ["- [x] R1.1"],
    runner: null,
    files: {
      [RECORD]: '[test]\nroot = "tests"\nrunner = "node fake-runner"\n',
      [TEST_FILE]: TWO_TESTS,
    },
  });
  const fake = fakeRunner();
  tool.verify(root, TEXTS, "A9.1", { run: fake.run });
  assert.equal(fake.calls[0].at(-1), "tests/test_x.py::test_a");
});

test("verify_step_naming_two_specifications", () => {
  const root = verifyProject({
    body: PASS_BODY,
    steps: ["- [x] R1.1"],
    files: { [TEST_FILE]: TWO_TESTS, "docs/specs/b.spec.md": specText(PASS_BODY) },
  });
  const fake = fakeRunner();
  const [state] = tool.verify(root, TEXTS, "A9.1", { run: fake.run });
  assert.equal(state.state, "not run");
  assert.ok(state.reason.includes("several specifications"));
  assert.deepEqual(fake.calls, []);
});

test("verify_runner_value_checked", () => {
  // an empty runner names the key; a value that is not a string is the record error, as [test] root is
  const empty = verifyProject({
    body: PASS_BODY,
    steps: ["- [x] R1.1"],
    runner: '""',
    files: { [TEST_FILE]: TWO_TESTS },
  });
  assert.equal(run(["verify", "A9.1", "--root", empty]).code, 2);
  const wrong = verifyProject({
    body: PASS_BODY,
    steps: ["- [x] R1.1"],
    runner: "5",
    files: { [TEST_FILE]: TWO_TESTS },
  });
  assert.equal(run(["verify", "A9.1", "--root", wrong]).code, 2);
});

test("verify_runner_unparsable", () => {
  // a runner shlexSplit refuses: the error names the key, the record's path, the value and the reason
  const root = verifyProject({
    body: PASS_BODY,
    steps: ["- [x] R1.1"],
    runner: '"python3 \'x"',
    files: { [TEST_FILE]: TWO_TESTS },
  });
  const said = run(["verify", "A9.1", "--root", root]);
  assert.equal(said.code, 2);
  assert.ok(said.stdout.includes("[test].runner"));
  assert.ok(said.stdout.includes(RECORD));
  assert.ok(said.stdout.includes("python3 'x")); // the value as written
  assert.ok(said.stdout.includes("quotation")); // the reason
});

test("verify_spaces_only_runner", () => {
  // a runner that splits to no words is no runner: the same error as no runner at all
  const root = verifyProject({
    body: PASS_BODY,
    steps: ["- [x] R1.1"],
    runner: '"   "',
    files: { [TEST_FILE]: TWO_TESTS },
  });
  const said = run(["verify", "A9.1", "--root", root]);
  assert.equal(said.code, 2);
  assert.ok(said.stdout.includes("[test].runner"));
});

test("verify_killed_by_signal", () => {
  // a runner killed by a signal: fail with a reason naming the signal, not a bare fail
  const root = verifyProject({
    body: PASS_BODY,
    steps: ["- [x] R1.1"],
    runner: "\"sh -c 'kill -9 $$'\"",
    files: { [TEST_FILE]: TWO_TESTS },
  });
  const [state] = tool.verify(root, TEXTS, "A9.1");
  assert.equal(state.state, "fail");
  assert.equal(state.reason, "killed by signal 9");
  assert.equal(run(["verify", "A9.1", "--root", root]).code, 1);
});

// a run stops everything it started (remark 1 on call-63d207755a) ----------------------------

/**
 * Whether `pid` is gone (or a zombie no one reaps) within `withinMs`.
 * @param {number} pid
 * @param {number} [withinMs]
 * @returns {boolean}
 */
function gone(pid, withinMs = 5000) {
  const deadline = Date.now() + withinMs;
  while (Date.now() < deadline) {
    try {
      process.kill(pid, 0);
    } catch (error) {
      if (/** @type {{code?: string}} */ (error).code === "ESRCH") {
        return true;
      }
      throw error;
    }
    const stat = `/proc/${pid}/stat`;
    if (fs.existsSync(stat) && fs.readFileSync(stat, "utf8").split(")").at(-1)?.trim().split(/ /)[0] === "Z") {
      return true;
    }
    Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 50);
  }
  return false;
}

/**
 * A project whose runner starts a background child of 61.5 s, writes its pid, then does `then`.
 * @param {string} then
 * @returns {{root: string, pidFile: string}}
 */
function childRunnerProject(then) {
  const root = verifyProject({
    body: PASS_BODY,
    steps: ["- [x] R1.1"],
    runner: null,
    files: { [TEST_FILE]: TWO_TESTS },
  });
  const pidFile = path.join(root, "child.pid");
  write(root, RECORD, `[test]\nrunner = "sh -c 'sleep 61.5 & echo $! > ${pidFile}; ${then}'"\n`);
  return { root, pidFile };
}

test("verify_timeout_stops_the_whole_run", { skip: process.platform === "win32" && "a process group is POSIX" }, () => {
  const { root, pidFile } = childRunnerProject("sleep 61.5");
  const texts = { ...TEXTS, verify: { ...TEXTS.verify, timeout_s: 1 } };
  const [state] = tool.verify(root, texts, "A9.1");
  assert.equal(state.state, "fail");
  assert.match(state.reason, /timed out/);
  assert.ok(gone(Number(fs.readFileSync(pidFile, "utf8").trim())), "the child of a timed-out run lives on");
});

test("verify_run_leaves_no_child", { skip: process.platform === "win32" && "a process group is POSIX" }, () => {
  const { root, pidFile } = childRunnerProject("echo done");
  const [state] = tool.verify(root, TEXTS, "A9.1");
  assert.equal(state.state, "pass");
  assert.ok(gone(Number(fs.readFileSync(pidFile, "utf8").trim())), "a background child outlives the run");
});

test(
  "verify_interrupt_stops_the_whole_run",
  { skip: process.platform === "win32" && "a process group is POSIX" },
  () => {
    const { root, pidFile } = childRunnerProject("sleep 61.5");
    const cli = fileURLToPath(new URL("./spec.mjs", import.meta.url));
    const child = spawn(process.execPath, [cli, "verify", "A9.1", "--root", root], { detached: true, stdio: "ignore" });
    const written = () => fs.existsSync(pidFile) && fs.readFileSync(pidFile, "utf8").trim() !== "";
    const deadline = Date.now() + 30000;
    while (!written() && Date.now() < deadline) {
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 50);
    }
    process.kill(-(/** @type {number} */ (child.pid)), "SIGINT");
    assert.ok(gone(Number(fs.readFileSync(pidFile, "utf8").trim())), "the child of an interrupted run lives on");
  },
);
