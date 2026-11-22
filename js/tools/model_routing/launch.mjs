/**
 * The launch layer: build a carrier's command for a target, and run it (ADR 0034/D09) — the
 * JavaScript twin of `tools/model_routing/launch.py` (ADR 0020 D01). The Python module is the
 * spec: the same input gives the same argv, the same output and the same exit status.
 *
 * Every process that starts another carrier — the second opinion, a dispatch, a measurement run —
 * goes through here, so the target grammar, the alias resolution, the effort check and the argv
 * have one owner (`routing.mjs`) and the run itself has one more (this module). It holds no policy
 * of its own and reads no configuration; the caller passes in everything it needs.
 *
 * Twin notes (`meta/conformance/DIVERGENCES.md`):
 * - Python raises `OSError` when a command cannot be started; here `run` throws `LaunchStartError`
 *   whose message is the reason spelled as Python's `OSError` is for the common causes;
 * - a signal-killed child is a negative return code, as in Python;
 * - `spawnSync` takes the options as one object, and `buildCommand` takes its target, project root
 *   and prompt as one request object where the Python takes them as separate parameters.
 */

import { spawnSync } from "node:child_process";
import os from "node:os";

import { providerRow, carrierCommand, resolveOpinionModel } from "./routing.mjs";
import { dictGet, pyStr, pyStrip, universalNewlines } from "../../common/pyvalue.mjs";

/** @typedef {import("./routing.mjs").AgentsData} AgentsData */
/** @typedef {import("./routing.mjs").LaunchTarget} LaunchTarget */
/** @typedef {import("./routing.mjs").ProviderAliases} ProviderAliases */
/** @typedef {import("../../common/pyvalue.mjs").Json} Json */

/** What one run produced: the carrier's output (its stderr after a `[stderr]` marker) and its exit status. */
export class Completed {
  /**
   * @param {string} output
   * @param {number} returncode
   */
  constructor(output, returncode) {
    this.output = output;
    this.returncode = returncode;
    Object.freeze(this);
  }
}

/** A command could not be started; the message is the reason, spelled as Python's `OSError` spells it. */
export class LaunchStartError extends Error {
  /** @param {string} message */
  constructor(message) {
    super(message);
    this.name = "LaunchStartError";
  }
}

/**
 * The reason `spawnSync` could not start a command, spelled as Python's `OSError` is for the common causes.
 * @param {Error & {code?: string}} error
 * @param {string} command
 * @returns {string}
 */
function _startReason(error, command) {
  if (error.code === "ENOENT") {
    return `[Errno 2] No such file or directory: '${command}'`;
  }
  if (error.code === "EACCES") {
    return `[Errno 13] Permission denied: '${command}'`;
  }
  return error.message;
}

/**
 * The argv that starts `target`: an alias replaced by its concrete id, then the carrier's own command.
 *
 * An alias with no concrete id refuses the build (`UnresolvedAliasError`), dry run or not: the
 * carrier is never sent a name it rejects (ADR 0024/D16). `prompt` rides as the last argument
 * unless the row feeds it on stdin. The argv is the read-only one: a write-capable launch asks
 * `carrierCommand` for its mode itself, once a carrier declares a write fence.
 * @param {AgentsData} data the parsed `tools/model_routing/agents.json`
 * @param {import("../../common/runtime.mjs").RuntimeData} runtimeData the parsed `common/runtime.json`
 * @param {Json} registry
 * @param {Record<string, ProviderAliases>} stored
 * @param {{target: LaunchTarget, projectRoot: string | null, prompt?: string | null}} request
 * @returns {string[]}
 */
export function buildCommand(data, runtimeData, registry, stored, { target, projectRoot, prompt = null }) {
  const model = resolveOpinionModel(data, registry, stored, target.carrier, target.model, projectRoot);
  return carrierCommand(data, runtimeData, registry, target.carrier, projectRoot, {
    model,
    effort: target.effort,
    prompt,
  });
}

/**
 * Whether the carrier's row takes the prompt on stdin rather than as an argument.
 * @param {AgentsData} data
 * @param {Json} registry
 * @param {string} carrier
 * @param {string | null} projectRoot
 * @returns {boolean}
 */
export function feedsPromptOnStdin(data, registry, carrier, projectRoot) {
  return pyStr(dictGet(providerRow(data, registry, carrier, projectRoot), "prompt", "argv")) === "stdin";
}

/**
 * Start `command` in `cwd` and wait for it; `LaunchStartError` says it could not be started.
 *
 * `stdinText` is fed to a carrier that reads its prompt there. Otherwise stdin is the null device,
 * which is EOF: a prompt that travels as an argument leaves the carrier no use for stdin, and an
 * inherited open pipe can hold one forever (`opencode run` does).
 * @param {string[]} command
 * @param {string} cwd
 * @param {Record<string, string | undefined>} env
 * @param {string | null} [stdinText]
 * @returns {Completed}
 */
export function run(command, cwd, env, stdinText = null) {
  const onStdin = stdinText !== null;
  const completed = spawnSync(command[0], command.slice(1), {
    cwd,
    env,
    encoding: "utf8",
    maxBuffer: Infinity,
    ...(onStdin ? { input: stdinText, stdio: ["pipe", "pipe", "pipe"] } : { stdio: ["ignore", "pipe", "pipe"] }),
  });
  // A child that exits without reading its stdin is not a failure to start (Python's `communicate`
  // swallows the broken pipe the same way).
  if (completed.error && !(onStdin && /** @type {{code?: string}} */ (completed.error).code === "EPIPE")) {
    throw new LaunchStartError(_startReason(completed.error, command[0]));
  }
  // A signal-killed child is a negative return code in Python.
  const returncode =
    completed.status ?? -(/** @type {Record<string, number>} */ (os.constants.signals)[completed.signal ?? ""] ?? 0);
  // Both twins read the pipes as UTF-8 with an undecodable byte as U+FFFD (`encoding: "utf8"`,
  // C120), then with universal newlines: `\r\n` and a lone `\r` arrive as `\n` (C115).
  const stdout = universalNewlines(completed.stdout);
  const stderr = universalNewlines(completed.stderr);
  let output = pyStrip(stdout);
  if (pyStrip(stderr) !== "") {
    output = pyStrip(`${output}\n\n[stderr]\n${pyStrip(stderr)}`);
  }
  return new Completed(output, returncode);
}
