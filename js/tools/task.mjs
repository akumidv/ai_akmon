#!/usr/bin/env node
/**
 * The task model's verbs: check a task's description against the contract, and say whether it is ready — the
 * JavaScript twin of `tools/task.py` (A94.1, ADR 0020 D01). The Python module is the spec: the same
 * lines and exit codes; its docstring carries the contract. The texts are the shared `tools/task.json` and
 * `tools/tasks/task_check.json`, read once by `main`.
 *
 * Twin notes (`meta/conformance/DIVERGENCES.md`):
 * - `main` is asynchronous and returns a promise of the exit code, as `stats` does: an adapter reads through
 *   `fetch` and a declared adapter module is a dynamic `import()`;
 * - the arguments are parsed by `node:util` `parseArgs` (DV12): a usage error is the one line
 *   `task.mjs: error: …` on stderr and exit 2.
 */

import fs from "node:fs";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

import { fill } from "../common/jsondata.mjs";
import { aitnaRoot, resolveProjectRoot } from "../common/project_root.mjs";
import { isDir, pyPath, readText } from "../common/pyvalue.mjs";
import { RecordError, readAkmonTomlStrict } from "../common/record.mjs";
import { parseSpec } from "./spec.mjs";
import { check, ContractError, contractTexts } from "./tasks/task_check.mjs";
import * as github from "./tasks/task_github.mjs";
import * as local from "./tasks/task_local.mjs";
import { TaskError, error, parseId, taskTexts } from "./tasks/task_model.mjs";
import { assess, makeReadiness } from "./tasks/task_ready.mjs";
import { Registry, locate, resourcesOf } from "./tasks/task_registry.mjs";

const PROG = "task.mjs";
const USAGE = `usage: ${PROG} check ID [--mode task|brief|portable] [--root DIR]
       ${PROG} ready ID [--root DIR]
`;

/**
 * The registry with the adapters akmon ships: `local` and `github`.
 * @returns {Registry}
 */
export function defaultRegistry() {
  const registry = new Registry();
  registry.register("local", local.createAdapter);
  registry.register("github", github.createAdapter);
  return registry;
}

/**
 * @param {string} root
 * @param {import("./tasks/task_model.mjs").TaskTexts} texts
 * @returns {Map<string, import("./tasks/task_registry.mjs").Resource>}
 */
function _resources(root, texts) {
  try {
    return resourcesOf(readAkmonTomlStrict(pyPath(aitnaRoot(root), texts.record_file)), texts);
  } catch (exc) {
    if (exc instanceof RecordError) {
      throw error(texts, "bad_record", { record: texts.record_file, reason: exc.message });
    }
    throw exc;
  }
}

/**
 * The task `taskId` names and the contract mode of its adapter's descriptions.
 * @param {import("./tasks/task_model.mjs").TaskId} taskId
 * @param {string} root
 * @param {Readonly<Record<string, string | undefined>>} environment
 * @param {import("./tasks/task_model.mjs").TaskTexts} texts
 * @returns {Promise<{task: import("./tasks/task_model.mjs").Task, mode: string}>}
 */
export async function readTask(taskId, root, environment, texts) {
  const context = { root, environment, texts };
  const adapter = await locate(taskId, _resources(root, texts), defaultRegistry(), context);
  return { task: await adapter.read(taskId.key), mode: adapter.mode };
}

/**
 * The specification the task links, parsed; `null` when it links none.
 * @param {import("./tasks/task_model.mjs").Task} task
 * @param {string} root
 * @param {import("./tasks/task_model.mjs").TaskTexts} texts
 * @returns {import("./spec.mjs").Spec | null}
 * @throws {TaskError} the link does not name a readable file under the project root
 */
export function linkedSpec(task, root, texts) {
  if (!task.spec) {
    return null;
  }
  try {
    return parseSpec(task.spec, readText(pyPath(root, task.spec)));
  } catch (exc) {
    const failure = /** @type {{code?: string, message: string}} */ (exc);
    const reason = failure.code === "ENOENT" ? "No such file or directory" : failure.message;
    throw error(texts, "spec_unreadable", { path: task.spec, id: task.id, reason });
  }
}

/**
 * @param {string[]} argv
 * @returns {string | {command: string, id: string, root: string | null, mode: string | null}}
 */
function _parse(argv) {
  const [command, ...rest] = argv;
  if (command !== "check" && command !== "ready") {
    return "a command is required: check or ready";
  }
  try {
    const { values, positionals } = parseArgs({
      args: rest,
      options: { root: { type: "string" }, "project-root": { type: "string" }, mode: { type: "string" } },
      allowPositionals: true,
      strict: true,
    });
    if (positionals.length !== 1) {
      return `${command} takes one ID, got ${positionals.length} arguments`;
    }
    if (command === "ready" && values.mode !== undefined) {
      return "unrecognized arguments: --mode";
    }
    return {
      command,
      id: positionals[0],
      root: values.root ?? values["project-root"] ?? null,
      mode: values.mode ?? null,
    };
  } catch (exc) {
    return /** @type {Error} */ (exc).message;
  }
}

/**
 * @param {string | null} explicit
 * @param {import("./tasks/task_model.mjs").TaskTexts} texts
 * @returns {string}
 */
function _rootOf(explicit, texts) {
  const { root, notice } = resolveProjectRoot(explicit);
  if (notice !== null) {
    throw new TaskError(notice);
  }
  if (explicit !== null && !isDir(root)) {
    throw error(texts, "no_project_root_dir", { path: root });
  }
  return root;
}

/**
 * @param {import("./tasks/task_model.mjs").TaskTexts} texts
 * @param {string} key
 * @param {Record<string, unknown>} values
 * @returns {string}
 */
function _say(texts, key, values) {
  return fill(
    texts.output[key],
    Object.fromEntries(Object.entries(values).map(([name, value]) => [name, String(value)])),
  );
}

/**
 * @param {import("./tasks/task_model.mjs").Task} task
 * @param {string} mode
 * @param {import("./tasks/task_check.mjs").CheckContext} context
 * @param {import("./tasks/task_check.mjs").ContractTexts} contract
 * @returns {import("./tasks/task_ready.mjs").Readiness}
 */
function _checked(task, mode, context, contract) {
  try {
    return makeReadiness({ ready: true, unknownSections: check(task.description, mode, context, contract) });
  } catch (exc) {
    if (exc instanceof ContractError) {
      return makeReadiness({ ready: false, problems: exc.problems });
    }
    throw exc;
  }
}

/**
 * @param {{command: string, id: string, root: string | null, mode: string | null}} args
 * @param {import("./tasks/task_model.mjs").TaskTexts} texts
 * @param {import("./tasks/task_check.mjs").ContractTexts} contract
 * @returns {Promise<number>}
 */
async function _run(args, texts, contract) {
  const root = _rootOf(args.root, texts);
  const taskId = parseId(args.id, texts);
  const { task, mode: adapterMode } = await readTask(taskId, root, process.env, texts);
  const mode = args.mode ?? adapterMode;
  const context = { root, spec: linkedSpec(task, root, texts) };
  const ready = args.command === "ready";
  const verdict = ready ? assess(task, mode, context, contract) : _checked(task, mode, context, contract);
  for (const problem of verdict.problems) {
    process.stderr.write(`error: ${_say(texts, ready ? "not_ready" : "refused", { id: task.id, problem })}\n`);
  }
  if (verdict.problems.length > 0) {
    return 1;
  }
  if (verdict.unknownSections.length > 0) {
    process.stdout.write(
      `${_say(texts, "unknown_sections", { id: task.id, names: verdict.unknownSections.join(", ") })}\n`,
    );
  }
  process.stdout.write(`${_say(texts, ready ? "ready_mechanical" : "check_ok", { id: task.id, mode })}\n`);
  return 0;
}

/**
 * CLI entry point; a refused description is one stderr line per problem and exit 1.
 * @param {string[]} [argv]
 * @returns {Promise<number>}
 */
export async function main(argv = process.argv.slice(2)) {
  if (argv.includes("-h") || argv.includes("--help")) {
    process.stdout.write(USAGE);
    return 0;
  }
  const parsed = _parse(argv);
  if (typeof parsed === "string") {
    process.stderr.write(`${USAGE}${PROG}: error: ${parsed}\n`);
    return 2;
  }
  try {
    return await _run(parsed, taskTexts(), contractTexts());
  } catch (exc) {
    if (exc instanceof TaskError) {
      process.stderr.write(`error: ${exc.message}\n`);
      return 1;
    }
    throw exc;
  }
}

/**
 * Whether node was told to execute `invoked` as this very module (see `akmon/cli.mjs`).
 * @param {string} invoked `process.argv[1]`, the path node was given
 * @returns {boolean}
 */
function runAsEntryPoint(invoked) {
  const self = fileURLToPath(import.meta.url);
  try {
    return fs.realpathSync(invoked) === fs.realpathSync(self);
  } catch {
    return invoked === self;
  }
}

if (process.argv[1] !== undefined && runAsEntryPoint(process.argv[1])) {
  process.exitCode = await main();
}
