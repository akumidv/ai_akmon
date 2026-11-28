/**
 * Readiness, the mechanical half — the JavaScript twin of `tools/tasks/task_ready.py` (A94.1, ADR 0020 D01,
 * design task-model §3.3, specification R5). The Python module is the spec; its docstring carries the contract.
 * The contract check in the task's mode comes first: a failure is `not ready`, with the check's problems, and no
 * model is asked. A task that passes goes on to the judged half, which A94.3 supplies as `judge`.
 */

import { check, ContractError } from "./task_check.mjs";

/**
 * A verdict: whether the task is ready, why not, the headings the contract does not know, and who judged.
 * @typedef {object} Readiness
 * @property {boolean} ready
 * @property {readonly string[]} problems
 * @property {readonly string[]} unknownSections
 * @property {boolean} judged
 */

/**
 * A verdict, its optional fields defaulted.
 * @param {{ready: boolean, problems?: readonly string[], unknownSections?: readonly string[], judged?: boolean}} fields
 * @returns {Readiness}
 */
export function makeReadiness(fields) {
  return Object.freeze({ problems: [], unknownSections: [], judged: false, ...fields });
}

/** @typedef {(task: import("./task_model.mjs").Task) => Readiness} Judge */

/**
 * The task's readiness: the contract check in `mode` first, the `judge` only for a task that passes it.
 * @param {import("./task_model.mjs").Task} task
 * @param {string} mode
 * @param {import("./task_check.mjs").CheckContext} context
 * @param {import("./task_check.mjs").ContractTexts} texts the contract's
 * @param {Judge | null} [judge]
 * @returns {Readiness}
 */
export function assess(task, mode, context, texts, judge = null) {
  /** @type {string[]} */
  let unknown;
  try {
    unknown = check(task.description, mode, context, texts);
  } catch (exc) {
    if (exc instanceof ContractError) {
      return makeReadiness({ ready: false, problems: exc.problems });
    }
    throw exc;
  }
  return judge === null ? makeReadiness({ ready: true, unknownSections: unknown }) : judge(task);
}
