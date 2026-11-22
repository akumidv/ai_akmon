/**
 * node:test for `js/tools/spec.mjs` — one test per Python test of `meta/tests/test_spec_check.py`, the
 * same names where the runner allows. The byte-level spec is the `tools/spec-check-*` scenarios of
 * `meta/conformance/scenarios`, run by `runner.py --impl node --area tools`.
 */

import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { exitCode, render } from "../common/findings.mjs";
import { readAkmonTomlStrict } from "../common/record.mjs";
import { tempDir } from "../common/temp_dir.test.mjs";
import {
  check,
  main,
  markerIsValid,
  parseAthlosGroups,
  parseSpec,
  scenarioAthloses,
  scenarioId,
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
const DEFAULT_BODY = `### R1 — One · ADDED · A9.1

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
 * A project: specs under `docs/design/`, the ergon `A9-demo` when `steps` is given, other files as named.
 * @param {{specs?: Record<string, string>, steps?: Record<string, string[]>, files?: Record<string, string>}} [options]
 * @returns {string}
 */
function project({ specs, steps, files } = {}) {
  const root = tempDir("akmon-spec-");
  write(root, RECORD, "");
  for (const [name, text] of Object.entries(specs ?? { "a.spec.md": specText() })) {
    write(root, `docs/design/${name}`, text);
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
  const body = `${DEFAULT_BODY}\n### R2 — Two · ADDED · A9.1\n\nThe check SHALL do two.\n`;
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
  const body = `### R1 — One · ADDED · A9.1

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
  const body = `### R1 — One · ADDED · A9.1, A9.2

The check SHALL do one.

- **R1.1 — untagged: the first athlos.** Test: \`unit a.py::test_a\`.
- **R1.2 — tagged.** Test: \`unit a.py::test_a\`. · A9.2

### R2 — Two · ADDED · A9.1–A9.3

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

const LANDED_BODY = `### R1 — One · A9.1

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
    "### R1 — T · MODIFIED (the rule · of (the other) doc) · A9.1\n### R2 — T · WRONG · A9.1\n",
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
  const modifying = DEFAULT_BODY.replace("ADDED", "MODIFIED (a.spec R1: the first rule)");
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
  const body = `\n${DEFAULT_BODY}\n### R2 — Two · ADDED · A9.1\n\nThe check SHALL do two.\n`;
  const root = project({ specs: { "a.spec.md": specText(body) } });
  const found = check(root, TEXTS);
  const [finding, ...rest] = withRule(found, "requirement-no-scenario");
  assert.equal(rest.length, 0);
  const cut = finding.target.lastIndexOf(":");
  const file = finding.target.slice(0, cut);
  const line = Number(finding.target.slice(cut + 1));
  const text = fs.readFileSync(path.join(root, file), "utf8").split("\n");
  assert.equal(file, "docs/design/a.spec.md");
  assert.ok(text[line - 1].startsWith("### R2 "));
  assert.ok(finding.fix.includes('add a line "- **R2.1 — '));
  assert.ok(found.every((item) => item.fix));
  const rendered = render(finding);
  assert.ok(rendered.includes("spec.requirement-no-scenario"));
  assert.ok(rendered.includes("docs/design/a.spec.md"));
});

test("reference_from_project_root", () => {
  const absolute = `/home/me/repo/${TEST_FILE.replace("tests/", "meta/tests/")}::test_a`;
  const body = `### R1 — One · A9.1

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
  const body = `${DEFAULT_BODY.replace(GOOD_TEST, `${TEST_FILE}::test_missing`)}\n### R2 — Two · ADDED · A9.1\n\nSHALL.\n`;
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
  assert.equal(run(["show"]).code, 2);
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
