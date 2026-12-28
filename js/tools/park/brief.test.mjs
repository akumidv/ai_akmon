/**
 * node:test for `js/tools/park/brief.mjs` — the twin of `meta/tests/test_brief_report.py`, one test per
 * scenario of the specification's R7, under the same names.
 */

import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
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

/**
 * @param {string} body
 * @returns {Record<string, string>}
 */
function scopeSections(body) {
  return { ...BRIEF_SECTIONS, Scope: `Checkpoint: meta/.ergon/A1-x/1/s1.md\n${body}` };
}

/**
 * @param {string} body
 * @param {string} dir
 * @returns {string[]} the problems of a refused Scope, in order
 */
function scopeProblems(body, dir) {
  try {
    checkBrief(document(scopeSections(body)), dir, TEXTS);
  } catch (exc) {
    assert.ok(exc instanceof BriefError);
    return exc.problems.filter((problem) => problem.includes(", which is outside"));
  }
  return assert.fail("the brief was not refused");
}

/**
 * Runs `body` with HOME set to `home`, restored afterwards.
 * @param {string} home
 * @param {() => void} body
 */
function withHome(home, body) {
  const saved = process.env.HOME;
  process.env.HOME = home;
  try {
    body();
  } finally {
    if (saved === undefined) {
      delete process.env.HOME;
    } else {
      process.env.HOME = saved;
    }
  }
}

test("test_a_scope_outside_the_project", () => {
  const dir = root();
  withHome(path.join(path.dirname(dir), "outside-home"), () => {
    const problems = scopeProblems("- `~/.tmp/x`\n- /tmp/x\n- `../sibling/x`\n- /tmp/x", dir);
    assert.equal(problems.length, 3);
    const names = ["~/.tmp/x", "/tmp/x", "../sibling/x"];
    names.forEach((name, index) => {
      assert.ok(problems[index].includes(`Scope names ${name},`));
      assert.ok(problems[index].includes(".tmp/"));
      assert.ok(problems[index].includes("Out of scope"));
    });
  });
});

test("test_the_main_checkout_is_inside", () => {
  const dir = tempDir("brief-mc-");
  const main = path.join(dir, "my proj");
  fs.mkdirSync(path.join(main, "docs", "adr"), { recursive: true });
  fs.mkdirSync(path.join(main, "docs", "design"));
  fs.writeFileSync(path.join(main, "docs", "adr", "a.md"), "adr\n");
  fs.writeFileSync(path.join(main, "docs", "design", "d.md"), "design\n");
  /** @param {string[]} args */
  const git = (args) => {
    const done = spawnSync("git", ["-C", main, ...args], {
      env: {
        ...process.env,
        GIT_AUTHOR_NAME: "t",
        GIT_AUTHOR_EMAIL: "t@t",
        GIT_COMMITTER_NAME: "t",
        GIT_COMMITTER_EMAIL: "t@t",
        GIT_CONFIG_GLOBAL: "/dev/null",
      },
      stdio: "pipe",
    });
    assert.equal(done.status, 0, done.stderr.toString());
  };
  git(["init", "-q", "-b", "main"]);
  git(["add", "."]);
  git(["commit", "-qm", "i"]);
  const worktree = path.join(main, ".worktrees", "A98-x.1");
  git(["worktree", "add", "-q", worktree, "-b", "_aitna/A98-x.1"]);
  const scope = `Checkpoint: ${main}/_aitna/.ergon/A98-x/1/handover/3/REPORT.md\nOwns tools/x.py.`;
  checkBrief(document({ ...BRIEF_SECTIONS, Scope: scope }), worktree, TEXTS);
  const climbing = "Checkpoint: ../../_aitna/.ergon/A98-x/1/handover/3/REPORT.md";
  checkBrief(document({ ...BRIEF_SECTIONS, Scope: climbing }), worktree, TEXTS);
  const [problem] = scopeProblems("- ../../../x", worktree);
  assert.ok(problem.includes("Scope names ../../../x,"));
});

test("test_a_scope_path_word", () => {
  const dir = root();
  withHome(path.join(path.dirname(dir), "outside-home"), () => {
    /** @param {string} body */
    const accepted = (body) => checkBrief(document(scopeSections(body)), dir, TEXTS);
    /** @param {string} body @returns {string} */
    const refused = (body) => {
      try {
        checkBrief(document(scopeSections(body)), dir, TEXTS);
      } catch (exc) {
        assert.ok(exc instanceof BriefError);
        return exc.message;
      }
      return assert.fail("the brief was not refused");
    };
    accepted("- types `/clear` and /compact");
    accepted("- `//x/y` comment");
    accepted("- about ~5 files, `~`, `~bob/x`, `~x/y`");
    accepted("- / and 1/2");
    accepted("- https://a.example/tmp/x and http://b/c");
    accepted("- src/a.py and src/../src/a");
    assert.ok(refused("- `/tmp`").includes("Scope names /tmp,"));
    assert.ok(refused("- /tmp/x.").includes("Scope names /tmp/x,"));
    assert.ok(refused("- /tmp/y:").includes("Scope names /tmp/y,"));
    assert.ok(refused("- `~/x`").includes("Scope names ~/x,"));
    assert.ok(refused("- ~/").includes("Scope names ~/,"));
    assert.ok(refused("- `$HOME/x`").includes("Scope names $HOME/x,"));
    assert.ok(refused("- `${HOME}/y`").includes("Scope names ${HOME}/y,"));
    assert.ok(refused("- file:///tmp/x").includes("Scope names file:///tmp/x,"));
  });
});

test("test_a_scope_tree_path_with_a_space", () => {
  const dir = tempDir("brief-space-");
  const project = path.join(dir, "my proj");
  fs.mkdirSync(path.join(project, "docs", "adr"), { recursive: true });
  fs.mkdirSync(path.join(project, "docs", "design"));
  fs.writeFileSync(path.join(project, "docs", "adr", "a.md"), "adr\n");
  fs.writeFileSync(path.join(project, "docs", "design", "d.md"), "design\n");
  checkBrief(document(scopeSections(`- write in ${project}/src only\n- ${project} itself`)), project, TEXTS);
  try {
    checkBrief(document(scopeSections(`- \`${project}2/x\``)), project, TEXTS);
  } catch (exc) {
    assert.ok(exc instanceof BriefError);
    assert.ok(exc.message.includes(`Scope names ${project}2/x,`));
    return;
  }
  assert.fail("the brief was not refused");
});

test("test_scope_paths_read_trees_once", () => {
  const dir = tempDir("brief-trees-");
  fs.mkdirSync(path.join(dir, "docs", "adr"), { recursive: true });
  fs.mkdirSync(path.join(dir, "docs", "design"));
  fs.writeFileSync(path.join(dir, "docs", "adr", "a.md"), "adr\n");
  fs.writeFileSync(path.join(dir, "docs", "design", "d.md"), "design\n");
  const realGit = spawnSync("sh", ["-c", "command -v git"], { encoding: "utf8" }).stdout.trim();
  const bin = path.join(dir, "bin");
  fs.mkdirSync(bin);
  const counter = path.join(dir, "git-calls");
  fs.writeFileSync(path.join(bin, "git"), `#!/bin/sh\necho called >> ${counter}\nexec ${realGit} "$@"\n`, {
    mode: 0o755,
  });
  const savedPath = process.env.PATH;
  process.env.PATH = `${bin}:${savedPath}`;
  try {
    checkBrief(document(BRIEF_SECTIONS), dir, TEXTS);
    assert.ok(!fs.existsSync(counter), "the trees were read without a path that needs them");
    assert.throws(() => checkBrief(document(scopeSections("- `/tmp/x`")), dir, TEXTS), BriefError);
    const calls = fs
      .readFileSync(counter, "utf8")
      .split("\n")
      .filter((line) => line !== "");
    assert.equal(calls.length, 1);
    assert.ok(calls[0] === "called");
  } finally {
    process.env.PATH = savedPath;
  }
});
