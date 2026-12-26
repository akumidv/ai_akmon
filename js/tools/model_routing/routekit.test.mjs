/**
 * Shared fixtures of the route and delivery tests, the twin of `meta/tests/routekit.py`: a fake `hc`
 * on PATH and a project to route in. No test starts a real session: the fake records every argument
 * list it gets and answers from a file. This file holds no test of its own.
 */

import fs from "node:fs";
import path from "node:path";

const FAKE_HC = `#!${process.execPath}
const fs = require("node:fs");
const here = __dirname;
const state = JSON.parse(fs.readFileSync(here + "/state.json", "utf8"));
const args = process.argv.slice(2);
fs.appendFileSync(here + "/calls.jsonl", JSON.stringify(args) + "\\n");
function fail(kind, code) {
  process.stderr.write(JSON.stringify({ error: { kind, message: kind } }) + "\\n");
  process.exit(code);
}
if (args[0] === "get") {
  const terminal = state.terminals[args[1]];
  if (terminal === undefined) fail("not_found", 3);
  console.log(JSON.stringify(terminal));
} else if (args[0] === "send") {
  if (state.terminals[args[1]] === undefined) fail("not_found", 3);
  if (state.send !== 0) fail("status_mismatch", state.send);
  console.log("{}");
} else if (args[0] === "run") {
  console.log(JSON.stringify({ address: state.opens }));
}
`;

/**
 * A terminal document as `hc get --json` gives it; `status` is the session's own, absent when empty.
 * @param {string} [address]
 * @param {{pid?: number, program?: string, cwd?: string, app?: string, state?: string}} [fields]
 */
export function terminal(address = "t1", { pid = 100, program = "claude", cwd = "/work", ...status } = {}) {
  return {
    address,
    state: "live",
    pid: 10,
    created_ms: 1000,
    cwd,
    foreground: { argv: [program], cwd, pid },
    status: Object.keys(status).length > 0 ? status : null,
  };
}

/** A fake `hc`: its folder goes on PATH. */
export class FakeHc {
  /** @param {string} folder */
  constructor(folder) {
    fs.mkdirSync(folder, { recursive: true });
    this.folder = folder;
    fs.writeFileSync(path.join(folder, "hc"), FAKE_HC, { mode: 0o755 });
    this.set({ t1: terminal("t1", { app: "claude-code", state: "idle" }) });
  }

  /**
   * What the fake answers from now on; `send` is the exit status of a send.
   * @param {Record<string, unknown>} terminals
   * @param {{send?: number, opens?: string}} [answers]
   */
  set(terminals, { send = 0, opens = "t9" } = {}) {
    fs.writeFileSync(path.join(this.folder, "state.json"), JSON.stringify({ terminals, send, opens }));
  }

  /**
   * The argument lists it was run with, those of `verb` when given.
   * @param {string} [verb]
   * @returns {string[][]}
   */
  calls(verb = "") {
    const log = path.join(this.folder, "calls.jsonl");
    const lines = fs.existsSync(log) ? fs.readFileSync(log, "utf8").split("\n").filter(Boolean) : [];
    return lines.map((line) => JSON.parse(line)).filter((args) => !verb || args[0] === verb);
  }
}

export const BRIEF = `# Brief

## Goal

Read one file.

## Sources

- \`docs/d.md@abc1234\` — design

## Scope

Checkpoint: meta/.ergon/A1-x/sessions/s1.md

## Out of scope

Everything else.

## Working shape

one pass

## Decided

none

## Open

none

## Do

1. Read it.

## Done when

- R1.1

## Report

As the report contract.
`;

export const REPORT_BODY = `
## Files changed

- tools/x.py

## Public signatures changed

none

## Tests changed

none

## Accept-when

| id | status | test |
|---|---|---|
| R1.1 | green | test_a |

## Decisions

none

## Out-of-scope findings

none

## Gates

- pytest → exit 0

## Commit

abc1234

## For the orchestrator

Done.
`;

/** A project root, a brief in it, a fake `hc`, and a clock the test moves. */
export class Project {
  /**
   * @param {string} folder a fresh scratch folder
   * @param {string} [name]
   */
  constructor(folder, name = "project") {
    this.root = path.join(folder, name);
    Project.addMarker(this.root);
    this.brief = Project.addBrief(this.root, "job");
    this.hc = new FakeHc(path.join(folder, "bin"));
    this.now = 1_000_000;
    /** @type {Record<string, string>} */
    this.env = { PATH: `${this.hc.folder}:/usr/bin:/bin` };
    /** @type {(seconds: number) => void} */
    this.sleep = (seconds) => {
      this.now += seconds;
    };
  }

  /**
   * What makes `root` a project root, with the one source the brief names.
   * @param {string} root
   */
  static addMarker(root) {
    fs.mkdirSync(path.join(root, "_aitna"), { recursive: true });
    fs.writeFileSync(path.join(root, "_aitna", ".akmon.toml"), "");
    fs.writeFileSync(path.join(root, "AGENTS.md"), "# agents\n");
    fs.mkdirSync(path.join(root, "docs"), { recursive: true });
    fs.writeFileSync(path.join(root, "docs", "d.md"), "design\n");
  }

  /**
   * Write the brief that follows its contract into `folder`.
   * @param {string} root
   * @param {string} folder
   * @returns {string}
   */
  static addBrief(root, folder) {
    const file = path.join(root, folder, "BRIEF.md");
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, BRIEF);
    return file;
  }

  /** @param {string} style the developer's work style */
  setStyle(style) {
    const file = path.join(this.root, "_aitna", ".local", "work.json");
    fs.mkdirSync(path.dirname(file), { recursive: true });
    fs.writeFileSync(file, JSON.stringify({ style }));
  }
}
