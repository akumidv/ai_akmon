#!/usr/bin/env node
/**
 * The specification check: `akmon tool spec check`, the steps of an athlos (`spec show <athlos>`), their run
 * through the project's runner (`spec verify <athlos>`), its landing
 * (`spec land`), a requirement's rename (`spec rename`) and the way back from a test (`spec show --test`) — the JavaScript twin of `tools/spec.py` (A89.1,
 * ADR 0020 D01). The Python module is the spec: the same findings in the same order, the same stdout
 * lines and exit codes; its docstring carries the full account of the rules. The texts are the shared
 * `tools/spec.json`, read once by `main`.
 *
 * Twin notes (`meta/conformance/DIVERGENCES.md`):
 * - the arguments are parsed by `node:util` `parseArgs` (ADR 0020 D08, DV12);
 * - Python's `\w`, `\d` and `\b` are Unicode-aware: the patterns here spell them with `\p{L}\p{N}_` and
 *   `\p{Nd}` under the `u` flag, and a Python `(?m)^` as `(?:^|(?<=\n))`;
 * - `Path.glob` is a small matcher here (`*`, `?`, `[…]` per component, `**` for any depth that does not
 *   follow symlinks); a glob that is empty, absolute or holds `..` is refused by both with the one shared text.
 */

import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import { posix } from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";

import { Finding, exitCode, printFindings, readFindingsData } from "../common/findings.mjs";
import { DataFileError, fill } from "../common/jsondata.mjs";
import { aitnaRoot, ergonRoot, resolveProjectRoot } from "../common/project_root.mjs";
import { RecordError } from "../common/record.mjs";
import {
  exceptionClassName,
  isDir,
  isFile,
  pyInt,
  pyPath,
  pyRepr,
  pyStrip,
  readText,
  universalNewlines,
} from "../common/pyvalue.mjs";
import { shlexJoin, shlexSplit } from "../common/shlex.mjs";
import { codePointCompare } from "../common/sort.mjs";
import {
  CLOSED_DIR_NAME,
  ParkError,
  athlosFileOf,
  athlosFolder,
  athlosTextWithoutSteps,
  ergonNames,
  parkTexts,
  readAthlosDoc,
  readPlan,
  writeFiles,
} from "./park/park.mjs";
import {
  ATHLOS_PARTS,
  CODE_SPAN,
  DELTA_SUFFIX,
  DESIGN_LINK,
  MARKER,
  NAME_FORM,
  REQUIREMENT_BODY,
  REQUIREMENT_HEAD,
  SpecError,
  TABLE_HEADER,
  WORD,
  displayPath,
  isDeltaName,
  markerGround,
  markerIsValid,
  parseAthlosGroups,
  parseRequirement,
  parseSpec,
  pathParts,
  readConfig,
  recordPath,
  relativeTo,
  requirementToken,
  resolveName,
  scenarioAthloses,
  scenarioId,
  specFiles,
  specTexts,
  splitTopLevel,
  taggedAthloses,
  unacceptedSpecs,
  visibleLines,
} from "./spec_parse.mjs";

// The plan-free layer lives in `spec_parse.mjs`; this module re-exports what its callers read here.
export {
  SpecError,
  isDeltaName,
  markerGround,
  markerIsValid,
  parseAthlosGroups,
  parseSpec,
  recordPath,
  scenarioAthloses,
  scenarioId,
  specFiles,
  specTexts,
  unacceptedSpecs,
};

/** @typedef {import("./spec_parse.mjs").SpecTexts} SpecTexts */
/** @typedef {import("./spec_parse.mjs").Reference} Reference */
/** @typedef {import("./spec_parse.mjs").Requirement} Requirement */
/** @typedef {import("./spec_parse.mjs").Scenario} Scenario */
/** @typedef {import("./spec_parse.mjs").TableRow} TableRow */
/** @typedef {import("./spec_parse.mjs").Spec} Spec */
/** @typedef {import("./spec_parse.mjs").SpecConfig} SpecConfig */

const PROG = "spec.mjs";
const MEASUREMENT_ID = /^M\p{Nd}+$/u;
const STEP = new RegExp(String.raw`^(?:([${WORD}.-]+)#)?(R\p{Nd}+(?:\.\p{Nd}+)?)(?:-(\S*))?(?![${WORD}-])`, "u");
// a citation of another specification's requirement by its token: `x#R2-keeps-ground`, `x.spec.md#R2.1-keeps-ground`
const CITATION = new RegExp(
  String.raw`(?<![${WORD}./#-])((?:[${WORD}.-]+/)*[${WORD}.-]+)#R(\p{Nd}+)(?:\.(\p{Nd}+))?-([a-z0-9]+(?:-[a-z0-9]+)*)`,
  "gu",
);
const CITATION_SKIPPED = ["reviews", "experiments", "archive"]; // under the dev root: point-in-time records (§4.3 rule 3)
const OTHER_SPEC = new RegExp(String.raw`([${WORD}./-]+\.spec)(?:\.md)?(?:#|\s+)R(\p{Nd}+)`, "gu");
const PLACEHOLDER_ID = "M<n>";
const NO_HINT = "<the path from the project root>";
const ADR_BLOCK = /ADR[ -]?(\p{Nd}+)\/D(\p{Nd}+)/gu;
const ADR_STATUS = /(?:^|(?<=\n))- \*\*Status:\*\*[ \t]*([^\n]*(?:\n[ \t]+\S[^\n]*)*)/u;
const STATUS_FOR = /^Accepted\s+for\s+(.*)$/su;
const STATUS_ACCEPTED = new RegExp(String.raw`^Accepted(?![${WORD}])`, "u");
const STATUS_RANGE = /D?(\p{Nd}+)\s*[\u2013-]\s*D?(\p{Nd}+)/gu;
const STATUS_BLOCK = new RegExp(String.raw`(?<![${WORD}])D(\p{Nd}+)(?![${WORD}])`, "gu");
const ADR_DIR = "docs/adr";
const TASK_ID = /^([A-Z]|_T)(\p{Nd}+)$/u;
const LOOSE_ID = /^(?:[A-Z]\p{Nd}+|_T\p{Nd}+)$/u;
const EXAMPLE_ATHLOS = "A90.1";
const RANGE_RUN = 3; // a run of this many consecutive requirements is written as a range

/** A test reference's path breaks the project-root rule; `rule` names the finding, `values` fill it. */
class SpecReferenceError extends Error {
  /**
   * @param {string} rule
   * @param {Record<string, string>} values
   */
  constructor(rule, values) {
    super(rule);
    this.name = "SpecReferenceError";
    this.rule = rule;
    this.values = values;
  }
}

/**
 * One step of an athlos file: its line, its state and, for an `R` step, the id and the name it names.
 * @typedef {{readonly line: number, readonly text: string, readonly checked: boolean, readonly spec: string, readonly scenario: string, readonly name: string}} Step
 */

/**
 * The steps of one athlos, read from its `ATHLOS.md`, with its name (the file's `name`) and its plan title.
 * @typedef {{readonly athlos: string, readonly file: string, readonly steps: readonly Step[], readonly path: string, readonly name: string, readonly title: string}} AthlosSteps
 */

/** @typedef {{readonly declared: ReadonlySet<string>, readonly athloses: readonly AthlosSteps[]}} Plans */

/** The findings of one run; `add` builds one from the stored text of a rule. */
class Report {
  /**
   * @param {SpecTexts} texts
   * @param {string} root
   */
  constructor(texts, root) {
    this.texts = texts;
    this.root = root;
    /** @type {Finding[]} */
    this.findings = [];
    this._data = readFindingsData();
  }

  /**
   * Append the finding of `rule` against `file` (and `line` when known).
   * @param {string} rule
   * @param {string} file
   * @param {number} line
   * @param {Record<string, unknown>} [values]
   */
  add(rule, file, line = 0, values = {}) {
    const stored = this.texts.rules[rule];
    /** @type {Record<string, string>} */
    const filled = {};
    for (const [name, value] of Object.entries(values)) {
      filled[name] = String(value);
    }
    const target = file && line ? `${file}:${line}` : file;
    this.findings.push(
      new Finding({
        severity: stored.severity,
        code: `spec.${rule}`,
        message: fill(stored.message, filled),
        target,
        fix: fill(stored.fix, filled),
        data: this._data,
      }),
    );
  }

  /**
   * `path` from the project root, or as it is when it lies outside it (a main checkout's ergon).
   * @param {string} path
   * @returns {string}
   */
  display(path) {
    return displayPath(path, this.root);
  }
}

/**
 * @param {number} line
 * @param {string} text
 * @param {boolean} checked
 * @returns {Step}
 */
function _stepOf(line, text, checked) {
  const match = STEP.exec(text);
  if (match === null) {
    return { line, text, checked, spec: "", scenario: "", name: "" };
  }
  return { line, text, checked, spec: match[1] ?? "", scenario: match[2], name: match[3] ?? "" };
}

/**
 * @param {string} athlos
 * @param {string} path
 * @param {import("./park/park.mjs").AthlosDoc} doc
 * @param {Report} report
 * @param {string} [title]
 * @returns {AthlosSteps}
 */
function _athlosSteps(athlos, path, doc, report, title = "") {
  const markers = [report.texts.step_unchecked, report.texts.step_checked];
  let stepLines = readText(path)
    .split("\n")
    .flatMap((line, index) => (markers.some((marker) => pyStrip(line).startsWith(marker)) ? [index + 1] : []));
  if (stepLines.length !== doc.steps.length) {
    stepLines = doc.steps.map(() => 0);
  }
  const steps = doc.steps.map(([text, checked], index) => _stepOf(stepLines[index], text, checked));
  return { athlos, file: report.display(path), steps, path, name: doc.header.name, title };
}

/**
 * @param {string} ergon
 * @param {import("./park/park.mjs").AthlosLine} line
 * @param {import("./park/park.mjs").ParkData} parkTexts_
 * @param {Report} report
 * @returns {AthlosSteps | null}
 */
function _readAthlosFile(ergon, line, parkTexts_, report) {
  const folder = athlosFolder(ergon, line.number);
  if (folder === null) {
    return null;
  }
  const path = athlosFileOf(folder);
  let doc;
  try {
    doc = readAthlosDoc(path, parkTexts_);
  } catch (exc) {
    if (!(exc instanceof ParkError)) {
      throw exc;
    }
    report.add("plan-unreadable", report.display(path), 0, { reason: exc.message });
    return null;
  }
  return doc === null ? null : _athlosSteps(line.id, path, doc, report, line.label);
}

/**
 * The plan of one ergon, or `null` (with a finding) when it cannot be read.
 * @param {string} ergon
 * @param {import("./park/park.mjs").ParkData} parkTexts_
 * @param {Report} report
 * @returns {import("./park/park.mjs").Plan | null}
 */
function _readErgonPlan(ergon, parkTexts_, report) {
  try {
    return readPlan(ergon, parkTexts_);
  } catch (exc) {
    if (!(exc instanceof ParkError)) {
      throw exc;
    }
    report.add("plan-unreadable", report.display(pyPath(ergon, "PLAN.md")), 0, { reason: exc.message });
    return null;
  }
}

/**
 * The plans of the ergons under the shared ergon root, or `null` when the project has no ergon root.
 *
 * Closed ergons only declare athloses (a landed specification names an archived one); the steps
 * of an athlos with no `ATHLOS.md` yet are not read, since none exist to compare.
 * @param {string} projectRoot
 * @param {Report} report
 * @returns {Plans | null}
 */
function readPlans(projectRoot, report) {
  const root = ergonRoot(projectRoot);
  if (!isDir(root)) {
    return null;
  }
  const texts = parkTexts();
  /** @type {Set<string>} */
  const declared = new Set();
  /** @type {AthlosSteps[]} */
  const athloses = [];
  for (const closed of [false, true]) {
    const base = closed ? pyPath(root, CLOSED_DIR_NAME) : root;
    for (const name of ergonNames(projectRoot, { closed })) {
      const plan = _readErgonPlan(pyPath(base, name), texts, report);
      for (const line of plan ? plan.athlos : []) {
        declared.add(line.id);
        const found = closed ? null : _readAthlosFile(pyPath(base, name), line, texts, report);
        if (found !== null) {
          athloses.push(found);
        }
      }
    }
  }
  return { declared, athloses };
}

// --------------------------------------------------------------------------------------
// test references
// --------------------------------------------------------------------------------------

/**
 * The longest tail of an absolute `path` that exists under the project root, as the path to write.
 * @param {string} path
 * @param {string} projectRoot
 * @returns {string}
 */
function _suffixHint(path, projectRoot) {
  const parts = pathParts(path);
  for (let start = 0; start < parts.length; start++) {
    if (fs.existsSync(pyPath(projectRoot, ...parts.slice(start)))) {
      return parts.slice(start).join("/");
    }
  }
  return NO_HINT;
}

/**
 * The file a reference's path names, written from the project root (D-A89-TESTREF (a)).
 * @param {string} pathText
 * @param {string} projectRoot
 * @param {string} testRoot
 * @returns {string}
 * @throws {SpecReferenceError} the path is absolute, or a bare file name where the record names no `[test] root`
 */
function _resolveReference(pathText, projectRoot, testRoot) {
  if (pathText.startsWith("/")) {
    const hint = relativeTo(pathText, projectRoot) ?? _suffixHint(pathText, projectRoot);
    throw new SpecReferenceError("reference-absolute", { path: pathText, hint });
  }
  if (!pathText.includes("/")) {
    if (!testRoot) {
      throw new SpecReferenceError("reference-bare", { path: pathText });
    }
    return pyPath(projectRoot, testRoot, pathText);
  }
  return pyPath(projectRoot, pathText);
}

/**
 * @param {string} name
 * @returns {string}
 */
function _escape(name) {
  return name.replace(/[.*+?^${}()|[\]\\/]/gu, "\\$&");
}

/**
 * A Python `\b` after `name`: the boundary is a word edge on the name's own last character.
 * @param {string} name
 * @returns {string}
 */
function _wordEnd(name) {
  const last = Array.from(name).at(-1) ?? "";
  return new RegExp(`^[${WORD}]$`, "u").test(last) ? `(?![${WORD}])` : `(?=[${WORD}])`;
}

/**
 * @param {string} text
 * @param {string} name
 * @param {string} suffix
 * @returns {boolean}
 */
function _defines(text, name, suffix) {
  const quoted = _escape(name);
  if (suffix === ".py") {
    return new RegExp(String.raw`(?:^|(?<=\n))\s*(?:(?:async\s+)?def|class)\s+${quoted}${_wordEnd(name)}`, "u").test(
      text,
    );
  }
  return new RegExp(String.raw`(?<![${WORD}$])${quoted}(?![${WORD}$])`, "u").test(text);
}

/**
 * `Path.suffix`: the last dot of the name onward, when the name does not begin or end with it.
 * @param {string} name
 * @returns {string}
 */
function _suffix(name) {
  const dot = name.lastIndexOf(".");
  return dot > 0 && dot < name.length - 1 ? name.slice(dot) : "";
}

/**
 * Why the referenced test does not exist, or `""` when it does.
 * @param {string} path
 * @param {string} name
 * @returns {string}
 */
function _missingReason(path, name) {
  if (!isFile(path)) {
    return "no such file";
  }
  const base = pathParts(path).at(-1) ?? "";
  const text = fs.readFileSync(path).toString("utf8").replace(/\r\n?/gu, "\n");
  if (name && !_defines(text, name, _suffix(base))) {
    return `${base} does not define ${name}`;
  }
  return "";
}

/**
 * @param {string} measurements
 * @param {string} identifier
 * @returns {boolean}
 */
function _hasMeasurement(measurements, identifier) {
  return new RegExp(String.raw`(?:^|(?<=\n))(?:-\s+|\|\s*)${_escape(identifier)}(?!\p{Nd})`, "u").test(measurements);
}

/**
 * Everything a check reads once at the entry: the root, the record's values, the specs, the plans.
 * @typedef {object} Run
 * @property {string} root
 * @property {SpecConfig} config
 * @property {readonly Spec[]} specs
 * @property {Plans | null} plans
 * @property {string} measurements
 * @property {string} measurementsFile
 * @property {Report} report
 */

/**
 * @param {Run} run
 * @param {Spec} spec
 * @param {Scenario} scenario
 * @param {Reference} reference
 * @param {boolean} enforce
 */
function _checkLive(run, spec, scenario, reference, enforce) {
  const target = reference.target;
  let exists;
  if (MEASUREMENT_ID.test(target)) {
    exists = _hasMeasurement(run.measurements, target);
  } else if (target === "" || target === PLACEHOLDER_ID) {
    exists = false;
  } else {
    run.report.add("reference-format", spec.path, scenario.line, {
      id: scenarioId(scenario),
      reference: reference.raw,
    });
    return;
  }
  if (enforce && !exists) {
    run.report.add("live-row", spec.path, scenario.line, {
      id: scenarioId(scenario),
      reference: reference.raw,
      measurements: run.measurementsFile,
    });
  }
}

/**
 * The file a reference names, or `null` (with a finding) when its path breaks the project-root rule.
 * @param {Run} run
 * @param {Spec} spec
 * @param {Scenario} scenario
 * @param {string} pathText
 * @returns {string | null}
 */
function _referencePath(run, spec, scenario, pathText) {
  try {
    return _resolveReference(pathText, run.root, run.config.testRoot);
  } catch (exc) {
    if (!(exc instanceof SpecReferenceError)) {
      throw exc;
    }
    run.report.add(exc.rule, spec.path, scenario.line, { id: scenarioId(scenario), ...exc.values });
    return null;
  }
}

/**
 * @param {Run} run
 * @param {Spec} spec
 * @param {Scenario} scenario
 * @param {Reference} reference
 * @param {boolean} enforce
 */
function _checkReference(run, spec, scenario, reference, enforce) {
  if (reference.kind === "live") {
    _checkLive(run, spec, scenario, reference, enforce);
    return;
  }
  if (reference.kind === "twin" && !reference.target) {
    return; // the node twin; its existence is the pairing gate's
  }
  const ident = scenarioId(scenario);
  const split = reference.target.indexOf("::");
  const pathText = split < 0 ? reference.target : reference.target.slice(0, split);
  const path = pathText ? _referencePath(run, spec, scenario, pathText) : null;
  if (!pathText) {
    run.report.add("reference-format", spec.path, scenario.line, { id: ident, reference: reference.raw });
  }
  const reason = path !== null && enforce ? _missingReason(path, _testName(reference)) : "";
  if (reason) {
    run.report.add("test-missing", spec.path, scenario.line, { id: ident, reference: reference.raw, why: reason });
  }
}

/**
 * The test a reference names: the last `::` part of its target; none for a `conf` file.
 * @param {Reference} reference
 * @returns {string}
 */
function _testName(reference) {
  const split = reference.target.indexOf("::");
  if (reference.kind === "conf" || split < 0) {
    return "";
  }
  return (
    reference.target
      .slice(split + 2)
      .split("::")
      .at(-1) ?? ""
  );
}

// --------------------------------------------------------------------------------------
// the rules that read one specification
// --------------------------------------------------------------------------------------

/**
 * @param {Run} run
 * @param {Spec} spec
 */
function _checkStage(run, spec) {
  if (!spec.stageLine) {
    run.report.add("stage-missing", spec.path);
  } else if (!run.report.texts.stages.includes(spec.stage)) {
    run.report.add("stage-invalid", spec.path, spec.stageLine, { stage: spec.stage });
  }
}

/**
 * @param {Spec} spec
 * @returns {boolean}
 */
function _isDelta(spec) {
  return isDeltaName(posix.basename(spec.path));
}

/**
 * The rule a bare `ADDED` answers to where one is due (in a specification, never in a delta), or `""`.
 * @param {Run} run
 * @param {Spec} spec
 * @param {Requirement} requirement
 * @returns {string}
 */
function _groundRule(run, spec, requirement) {
  if (requirement.marker !== "ADDED" || _isDelta(spec)) {
    return "";
  }
  return run.config.requireGround ? "ground-missing" : "ground-waiting";
}

/**
 * Whether a requirement of `spec` may carry no marker: in an `accepted` or `landed` specification, never in a delta.
 * @param {Spec} spec
 * @returns {boolean}
 */
function _bareAllowed(spec) {
  return !_isDelta(spec) && (spec.stage === "accepted" || spec.stage === "landed");
}

/**
 * @param {Run} run
 * @param {Spec} spec
 * @param {Requirement} requirement
 */
function _checkMarker(run, spec, requirement) {
  const values = { number: requirement.number, marker: requirement.marker };
  const landed = spec.stage === "landed" && !_isDelta(spec);
  if (requirement.marker && !markerIsValid(requirement.marker)) {
    run.report.add("marker", spec.path, requirement.line, values);
  } else if (_groundRule(run, spec, requirement) && !landed) {
    run.report.add(_groundRule(run, spec, requirement), spec.path, requirement.line, { number: requirement.number });
  } else if (requirement.marker && landed) {
    run.report.add("landed-marker", spec.path, requirement.line, values);
  } else if (!requirement.marker && !_bareAllowed(spec)) {
    // a requirement with no marker is landed, whatever the stage of a specification that other athloses
    // have not finished landing (design section 6.1, item 3); a delta is never landed, so each of its
    // requirements keeps its marker
    run.report.add("marker", spec.path, requirement.line, { number: requirement.number, marker: "(none)" });
  }
}

/**
 * @param {Run} run
 * @param {Spec} spec
 */
function _checkRequirements(run, spec) {
  const withScenario = new Set(spec.scenarios.map((scenario) => scenario.requirement));
  for (const requirement of spec.requirements) {
    if (requirement.malformed) {
      run.report.add("requirement-line", spec.path, requirement.line, {
        number: requirement.number,
        text: requirement.text,
      });
      continue;
    }
    _checkMarker(run, spec, requirement);
    _checkRequirementName(run, spec, requirement);
    if (requirement.athlosError) {
      run.report.add("athlos-tag", spec.path, requirement.line, {
        number: requirement.number,
        text: requirement.athlosText,
      });
    }
    if (!withScenario.has(requirement.number)) {
      run.report.add("requirement-no-scenario", spec.path, requirement.line, { number: requirement.number });
    }
  }
}

/**
 * A heading carries the requirement's name, 2 to 4 lowercase words joined by `-` (R15.1).
 * @param {Run} run
 * @param {Spec} spec
 * @param {Requirement} requirement
 */
function _checkRequirementName(run, spec, requirement) {
  const values = { number: requirement.number, title: requirement.title };
  if (!requirement.name) {
    run.report.add("name-missing", spec.path, requirement.line, values);
  } else if (!NAME_FORM.test(requirement.name)) {
    run.report.add("name-form", spec.path, requirement.line, { name: requirement.name, ...values });
  }
}

/**
 * A `(spec path, scenario id)` pair as one set member.
 * @param {string} path
 * @param {string} ident
 * @returns {string}
 */
function _pairKey(path, ident) {
  return `${path}\u0000${ident}`;
}

/**
 * @param {Run} run
 * @param {Spec} spec
 * @param {ReadonlySet<string>} checked
 */
function _checkScenarios(run, spec, checked) {
  const numbers = new Set(spec.requirements.map((requirement) => requirement.number));
  for (const scenario of spec.scenarios) {
    const ident = scenarioId(scenario);
    if (!numbers.has(scenario.requirement)) {
      run.report.add("scenario-orphan", spec.path, scenario.line, { id: ident, number: scenario.requirement });
    } else if (scenarioAthloses(spec, scenario).length === 0) {
      run.report.add("scenario-athlos", spec.path, scenario.line, { id: ident, number: scenario.requirement });
    }
    if (scenario.references.length === 0) {
      run.report.add("scenario-no-test", spec.path, scenario.line, { id: ident });
    }
    const enforce = spec.stage === "landed" || checked.has(_pairKey(spec.path, ident));
    for (const reference of scenario.references) {
      _checkReference(run, spec, scenario, reference, enforce);
    }
  }
}

/**
 * Requirement numbers as `R1, R3` with a run of three or more as a range; `—` for none.
 * @param {Iterable<number>} numbers
 * @returns {string}
 */
function _requirementText(numbers) {
  const ordered = [...new Set(numbers)].sort((left, right) => left - right);
  /** @type {string[]} */
  const pieces = [];
  let index = 0;
  while (index < ordered.length) {
    let end = index;
    while (end + 1 < ordered.length && ordered[end + 1] === ordered[end] + 1) {
      end++;
    }
    if (end - index + 1 >= RANGE_RUN) {
      pieces.push(`R${ordered[index]}–R${ordered[end]}`);
    } else {
      pieces.push(...ordered.slice(index, end + 1).map((number) => `R${number}`));
    }
    index = end + 1;
  }
  return pieces.join(", ") || "—";
}

/**
 * @param {string} left
 * @param {string} right
 * @returns {number}
 */
function _compareAthloses(left, right) {
  return _compareKeys(_athlosKey(left), _athlosKey(right));
}

/**
 * The sort key of an athlos id: its task's letter, the task's number and the athlos's number, as numbers
 * (`A9.1` before `A9.10` before `A10.1`); a string that is no athlos id sorts by itself.
 * @param {string} athlos
 * @returns {[string, number, number]}
 */
function _athlosKey(athlos) {
  const match = ATHLOS_PARTS.exec(athlos);
  const task = match === null ? null : TASK_ID.exec(match[1]);
  if (match === null || task === null) {
    return [athlos, 0, 0];
  }
  return [task[1], pyInt(task[2]), pyInt(match[2])];
}

/**
 * @param {readonly [string, number, number]} one
 * @param {readonly [string, number, number]} other
 * @returns {number}
 */
function _compareKeys(one, other) {
  return codePointCompare(one[0], other[0]) || one[1] - other[1] || one[2] - other[2];
}

/**
 * @param {ReadonlySet<number>} left
 * @param {ReadonlySet<number>} right
 * @returns {boolean}
 */
function _sameNumbers(left, right) {
  return left.size === right.size && [...left].every((number) => right.has(number));
}

/**
 * `athlos -> requirement numbers` derived from the scenarios' tags: what the summary table must say.
 * @param {Spec} spec
 * @returns {Map<string, Set<number>>}
 */
function _athlosRequirements(spec) {
  /** @type {Map<string, Set<number>>} */
  const derived = new Map();
  for (const scenario of spec.scenarios) {
    for (const athlos of scenarioAthloses(spec, scenario)) {
      derived.set(athlos, (derived.get(athlos) ?? new Set()).add(scenario.requirement));
    }
  }
  return derived;
}

/**
 * @param {Run} run
 * @param {Spec} spec
 */
function _checkTable(run, spec) {
  const derived = _athlosRequirements(spec);
  if (!spec.tableLine) {
    if (derived.size > 0 && !_isDelta(spec)) {
      const first = [...derived.keys()].sort(_compareAthloses)[0];
      run.report.add("table-missing", spec.path, 0, {
        athlos: first,
        derived: _requirementText(derived.get(first) ?? []),
      });
    }
    return;
  }
  const listed = new Map(spec.table.map((row) => [row.athlos, row]));
  const lastLine = Math.max(spec.tableLine, ...spec.table.map((row) => row.line));
  for (const athlos of [...new Set([...derived.keys(), ...listed.keys()])].sort(_compareAthloses)) {
    _checkTableRow(run, spec, { athlos, wanted: derived.get(athlos) ?? new Set(), row: listed.get(athlos) }, lastLine);
  }
}

/**
 * One athlos of the table against what the tags derive; a finding when they differ.
 * @param {Run} run
 * @param {Spec} spec
 * @param {{athlos: string, wanted: ReadonlySet<number>, row: TableRow | undefined}} entry
 * @param {number} lastLine
 */
function _checkTableRow(run, spec, entry, lastLine) {
  const { athlos, wanted, row } = entry;
  if (row === undefined ? wanted.size === 0 : _sameNumbers(row.requirements, wanted)) {
    return;
  }
  run.report.add("table", spec.path, row ? row.line : lastLine, {
    athlos,
    listed: row ? _requirementText(row.requirements) : "no row",
    derived: _requirementText(wanted),
  });
}

/**
 * @param {Run} run
 * @param {Spec} spec
 */
function _checkOpen(run, spec) {
  const rule = spec.stage === "accepted" || spec.stage === "landed" ? "open-marker" : "open-listed";
  for (const [line, code] of spec.opens) {
    run.report.add(rule, spec.path, line, { code, stage: spec.stage });
  }
}

/**
 * What landing `spec` names in a fix: its path, or `A9.1 for x.spec.md` for a delta.
 *
 * A fix never carries a delta's path: the one-sentence check reads its `.A` as a sentence break.
 * @param {Spec} spec
 * @returns {string}
 */
function _landing(spec) {
  return spec.delta ? `${spec.delta} for ${spec.subject}` : spec.path;
}

/**
 * Where a fix points in `spec`: its path, or `the A9.1 delta of x.spec.md` for a delta.
 * @param {Spec} spec
 * @returns {string}
 */
function _where(spec) {
  return spec.delta ? `the ${spec.delta} delta of ${spec.subject}` : spec.path;
}

/**
 * @param {Run} run
 * @param {Spec} spec
 */
function _checkModified(run, spec) {
  if (spec.stage === "landed") {
    return;
  }
  const byStem = new Map(run.specs.filter((other) => other !== spec).map((other) => [other.stem, other]));
  for (const requirement of spec.requirements) {
    if (!requirement.marker.startsWith("MODIFIED")) {
      continue;
    }
    for (const match of requirement.marker.matchAll(OTHER_SPEC)) {
      const other = byStem.get(posix.basename(match[1]));
      const number = pyInt(match[2]);
      if (other !== undefined && other.requirements.some((item) => item.number === number)) {
        run.report.add("stale", spec.path, requirement.line, {
          number,
          other: other.path,
          spec: spec.path,
          landing: _landing(spec),
        });
      }
    }
  }
}

/**
 * A file name used by two specifications fails, naming both: the check finds one by its name (R7.3).
 * @param {Run} run
 */
function _checkNames(run) {
  /** @type {Map<string, string>} */
  const first = new Map();
  for (const spec of run.specs) {
    const name = posix.basename(spec.path);
    const known = first.get(name);
    if (known === undefined) {
      first.set(name, spec.path);
    } else {
      run.report.add("name-twice", spec.path, 0, { name, first: known, path: spec.path });
    }
  }
}

/**
 * A specification and its delta files share one key: their folder and the specification's stem.
 * @param {Spec} spec
 * @returns {string}
 */
function _familyKey(spec) {
  return `${posix.dirname(spec.path)}\u0000${spec.family}`;
}

/**
 * The name a citation gives the specification of `spec`: `x` for `x.spec.md` and its deltas.
 * @param {Spec} spec
 * @returns {string}
 */
function _subject(spec) {
  return spec.family.replace(/\.spec$/u, "");
}

/**
 * @param {Requirement} requirement
 * @returns {boolean}
 */
function _named(requirement) {
  return NAME_FORM.test(requirement.name);
}

/**
 * `family key -> requirement number -> its names`: a delta that renames adds one while it is open (§4.3).
 * @param {Iterable<Spec>} specs
 * @returns {Map<string, Map<number, Set<string>>>}
 */
function _familyNames(specs) {
  /** @type {Map<string, Map<number, Set<string>>>} */
  const names = new Map();
  for (const spec of specs) {
    for (const requirement of spec.requirements) {
      if (_named(requirement)) {
        const numbers = names.get(_familyKey(spec)) ?? new Map();
        names.set(_familyKey(spec), numbers);
        numbers.set(requirement.number, (numbers.get(requirement.number) ?? new Set()).add(requirement.name));
      }
    }
  }
  return names;
}

/**
 * A name two requirements of one specification and its delta files carry fails, naming both (R15.2).
 *
 * A delta's requirement that keeps its number (`MODIFIED`) keeps its name: one number, one name, no clash.
 * @param {Run} run
 */
function _checkRequirementNames(run) {
  /** @type {Map<string, [number, string]>} */
  const seen = new Map();
  const ordered = [...run.specs].sort(
    (left, right) =>
      codePointCompare(posix.dirname(left.path), posix.dirname(right.path)) ||
      codePointCompare(left.family, right.family) ||
      Number(Boolean(left.delta)) - Number(Boolean(right.delta)) ||
      codePointCompare(left.path, right.path),
  );
  for (const spec of ordered) {
    for (const requirement of spec.requirements) {
      if (!_named(requirement)) {
        continue;
      }
      const key = `${_familyKey(spec)}\u0000${requirement.name}`;
      const first = seen.get(key) ?? /** @type {[number, string]} */ ([requirement.number, spec.path]);
      seen.set(key, first);
      if (first[0] !== requirement.number) {
        run.report.add("requirement-name-twice", spec.path, requirement.line, {
          name: requirement.name,
          number: requirement.number,
          path: spec.path,
          other_number: first[0],
          other: first[1],
          subject: _subject(spec),
        });
      }
    }
  }
}

/**
 * @param {Spec} spec
 * @returns {Set<number>}
 */
function _addedNumbers(spec) {
  return new Set(
    spec.requirements.filter((requirement) => requirement.marker.startsWith("ADDED")).map((item) => item.number),
  );
}

/**
 * `Path(path).parent` as its components, for a comparison as `pathlib` makes it.
 * @param {string} path
 * @returns {string}
 */
function _parentKey(path) {
  return pathParts(path).slice(0, -1).join("/");
}

/**
 * The deltas of `spec`'s subject beside it, `spec` among them.
 * @param {Run} run
 * @param {Spec} spec
 * @param {Spec} base
 * @returns {Spec[]}
 */
function _siblingDeltas(run, spec, base) {
  const parent = _parentKey(spec.path);
  return run.specs.filter(
    (other) =>
      other.delta && other.subject === spec.subject && other.path !== base.path && _parentKey(other.path) === parent,
  );
}

/**
 * The path of the specification or earlier delta that already holds `requirement`'s added number, or `""`,
 * with what it holds (`R4`, or `R4 or a higher number` for the specification).
 * @param {Spec} base
 * @param {readonly Spec[]} earlier
 * @param {Requirement} requirement
 * @returns {{other: string, holds: string}}
 */
function _numberClash(base, earlier, requirement) {
  const number = requirement.number;
  const highest = Math.max(0, ...base.requirements.map((item) => item.number));
  if (number <= highest) {
    return { other: base.path, holds: `R${number} or a higher number` };
  }
  const found = earlier.find((other) => _addedNumbers(other).has(number));
  return { other: found?.path ?? "", holds: `R${number}` };
}

/**
 * Deltas in the order a plan names them: by athlos id, then by path.
 * @param {Spec} left
 * @param {Spec} right
 * @returns {number}
 */
function _compareDeltas(left, right) {
  return _compareAthloses(left.delta, right.delta) || codePointCompare(left.path, right.path);
}

/**
 * The numbers of a delta against its specification and the deltas before it (R8).
 * @param {Run} run
 * @param {Spec} spec
 * @param {Spec} base
 */
function _checkDeltaNumbers(run, spec, base) {
  const deltas = _siblingDeltas(run, spec, base);
  const held = new Set(base.requirements.map((requirement) => requirement.number));
  const highest = Math.max(0, ...held);
  const nextFree = Math.max(highest, ...deltas.flatMap((other) => [..._addedNumbers(other)])) + 1;
  const earlier = deltas.filter((other) => _compareDeltas(other, spec) < 0).sort(_compareDeltas);
  for (const requirement of spec.requirements) {
    const number = requirement.number;
    if (requirement.marker.startsWith("ADDED")) {
      const { other, holds } = _numberClash(base, earlier, requirement);
      if (other) {
        run.report.add("delta-number", spec.path, requirement.line, {
          number,
          other,
          path: spec.path,
          holds,
          next: nextFree,
        });
      }
    } else if (/^(?:MODIFIED|REMOVED)/u.test(requirement.marker) && !held.has(number)) {
      run.report.add("delta-change-unknown", spec.path, requirement.line, { number, spec: base.path });
    }
  }
}

/**
 * Whether an ADR's `Status` text accepts decision block `D<block>`.
 *
 * `Accepted` (alone, or followed by anything but `for`) accepts every block; `Accepted for **D01–D19**` accepts the
 * blocks its first sentence lists, singly or as a range; any other status accepts none.
 * @param {string} status
 * @param {number} block
 * @returns {boolean}
 */
function _statusAccepts(status, block) {
  const text = status.trim().split(/\s+/u).join(" ");
  const listed = STATUS_FOR.exec(text);
  if (listed === null) {
    return STATUS_ACCEPTED.test(text);
  }
  const sentence = listed[1].split(/\.\s|\.$/u)[0];
  const ranges = [...sentence.matchAll(STATUS_RANGE)].map((found) => [pyInt(found[1]), pyInt(found[2])]);
  const singles = [...sentence.matchAll(STATUS_BLOCK)].map((found) => pyInt(found[1]));
  return singles.includes(block) || ranges.some(([low, high]) => low <= block && block <= high);
}

/**
 * `[why, file]` when ADR `adr` does not accept `D<block>`, `["", file]` when it does.
 * @param {Run} run
 * @param {string} adr
 * @param {number} block
 * @returns {[string, string]}
 */
function _adrRefusal(run, adr, block) {
  const folder = pyPath(run.root, ADR_DIR);
  const prefix = `${adr}-`;
  const names = fs
    .readdirSync(folder)
    .filter((name) => name.startsWith(prefix) && name.endsWith(".md") && name.length >= prefix.length + 3)
    .sort(codePointCompare);
  if (names.length === 0) {
    return [`no ${ADR_DIR}/${adr}-*.md file holds it`, `${ADR_DIR}/${adr}-<name>.md`];
  }
  const shown = `${ADR_DIR}/${names[0]}`;
  const held = ADR_STATUS.exec(readText(pyPath(folder, names[0])));
  if (held === null) {
    return [`${shown} states no Status`, shown];
  }
  return _statusAccepts(held[1], block) ? ["", shown] : [`the Status of ${shown} does not accept it`, shown];
}

/**
 * An `accepted` or `landed` specification never runs ahead of the ADR block it rests on (R13).
 *
 * A project with no `docs/adr` folder has no ADR to read, and a `proposed` specification may wait for one.
 * @param {Run} run
 * @param {Spec} spec
 */
function _checkGroundStage(run, spec) {
  if (!["accepted", "landed"].includes(spec.stage) || !isDir(pyPath(run.root, ADR_DIR))) {
    return;
  }
  for (const requirement of spec.requirements) {
    for (const found of requirement.ground.matchAll(ADR_BLOCK)) {
      const adr = found[1].padStart(4, "0");
      const block = pyInt(found[2]);
      const [why, shown] = _adrRefusal(run, adr, block);
      if (why) {
        run.report.add("ground-block", spec.path, requirement.line, {
          number: requirement.number,
          block: `ADR ${adr}/D${String(block).padStart(2, "0")}`,
          why,
          adr: shown,
          stage: spec.stage,
          where: _where(spec),
        });
      }
    }
  }
}

/**
 * The delta file name to write instead of `name`: its subject and an athlos id, such as `x.A9.1.delta.spec.md`.
 *
 * A name that carries an ergon or task id alone (`x.A9.delta.spec.md`) keeps it and gains the athlos number.
 * @param {string} name
 * @returns {string}
 */
function _deltaNameExample(name) {
  const stem = name.endsWith(DELTA_SUFFIX) ? name.slice(0, -DELTA_SUFFIX.length) : name;
  const dot = stem.lastIndexOf(".");
  const subject = dot < 0 ? "" : stem.slice(0, dot);
  const last = dot < 0 ? stem : stem.slice(dot + 1);
  if (!subject) {
    return `${last}.${EXAMPLE_ATHLOS}${DELTA_SUFFIX}`;
  }
  return `${subject}.${LOOSE_ID.test(last) ? `${last}.1` : EXAMPLE_ATHLOS}${DELTA_SUFFIX}`;
}

/**
 * The rules of a delta file (R8): its specification beside it and landed, its numbers, its own stage.
 * @param {Run} run
 * @param {Spec} spec
 */
function _checkDelta(run, spec) {
  if (!spec.delta) {
    const name = posix.basename(spec.path);
    run.report.add("delta-name", spec.path, 0, { name, example: _deltaNameExample(name) });
    return;
  }
  if (spec.stage === "landed") {
    run.report.add("delta-landed", spec.path, spec.stageLine);
  }
  const parent = _parentKey(spec.path);
  const basePath = [...(parent ? [parent] : []), spec.subject].join("/");
  const base = run.specs.find((other) => other.path === basePath);
  if (base === undefined) {
    run.report.add("delta-spec-missing", spec.path, 0, { spec: basePath });
    return;
  }
  if (base.stage !== "landed") {
    run.report.add("delta-spec-unlanded", spec.path, 0, { spec: base.path, stage: base.stage || "without a stage" });
  }
  _checkDeltaNumbers(run, spec, base);
}

// --------------------------------------------------------------------------------------
// the rules that read plans
// --------------------------------------------------------------------------------------

/**
 * `(spec path, athlos) -> {scenario id: scenario}` for every scenario by its resolved athloses.
 * @param {Run} run
 * @returns {Map<string, Map<string, Scenario>>}
 */
function _belonging(run) {
  /** @type {Map<string, Map<string, Scenario>>} */
  const found = new Map();
  for (const spec of run.specs) {
    for (const scenario of spec.scenarios) {
      for (const athlos of scenarioAthloses(spec, scenario)) {
        const key = _pairKey(spec.path, athlos);
        found.set(key, (found.get(key) ?? new Map()).set(scenarioId(scenario), scenario));
      }
    }
  }
  return found;
}

/**
 * @param {Spec} spec
 * @param {string} ident
 * @param {boolean} qualified
 * @returns {string}
 */
function _stepText(spec, ident, qualified) {
  return qualified ? `${spec.family}#${ident}` : ident;
}

/**
 * The distinct families of `specs` in their order: a delta and its specification are one.
 * @param {readonly Spec[]} specs
 * @returns {string[]}
 */
function _families(specs) {
  return [...new Set(specs.map((spec) => spec.family))];
}

/**
 * The qualified ids an ambiguous step may be written as, one per family.
 * @param {Step} step
 * @param {readonly Spec[]} tagging
 * @returns {string}
 */
function _choices(step, tagging) {
  return _families(tagging)
    .map((family) => `"${family}#${step.scenario}"`)
    .join(" or ");
}

/**
 * The requirement number of a scenario id: `R2.3` is `2`.
 * @param {string} ident
 * @returns {number}
 */
function _requirementNumber(ident) {
  return pyInt(ident.slice(1).split(".")[0]);
}

/**
 * A step's name, when written, is its requirement's (R15.5); a bare step is valid.
 *
 * `matches` are the specifications the step resolves in, empty when it is ambiguous: only one is read.
 * @param {Run} run
 * @param {AthlosSteps} steps
 * @param {Step} step
 * @param {readonly Spec[]} matches
 * @param {ReadonlyMap<string, ReadonlyMap<number, ReadonlySet<string>>>} names
 */
function _checkStepName(run, steps, step, matches, names) {
  if (matches.length !== 1) {
    return;
  }
  const spec = matches[0];
  const number = _requirementNumber(step.scenario);
  const known = names.get(_familyKey(spec))?.get(number) ?? new Set();
  if (!step.name || known.size === 0 || resolveName(step.name, known)) {
    return;
  }
  const own =
    spec.requirements.find((item) => item.number === number && _named(item))?.name ??
    [...known].sort(codePointCompare)[0];
  const prefix = step.spec ? `${step.spec}#` : "";
  run.report.add("step-name", steps.file, step.line, {
    step: step.text,
    athlos: steps.athlos,
    id: step.scenario,
    token: `${prefix}${step.scenario}-${own}`,
  });
}

/**
 * @param {Run} run
 * @param {AthlosSteps} steps
 * @param {readonly Spec[]} tagging
 * @param {{belonging: ReadonlyMap<string, ReadonlyMap<string, Scenario>>, checked: Set<string>, names: ReadonlyMap<string, ReadonlyMap<number, ReadonlySet<string>>>}} lookups
 *   what the plans pass reads once for every athlos
 */
function _checkOneAthlos(run, steps, tagging, lookups) {
  const { belonging, checked, names } = lookups;
  const athlos = steps.athlos;
  /** @type {Set<string>} */
  const covered = new Set();
  const context = { run, steps, tagging, belonging, covered, checked, names };
  for (const step of steps.steps) {
    if (step.scenario) {
      // a step without an `R<n>` id is free text (R3.6)
      _checkStepOf(context, step);
    }
  }
  for (const spec of tagging) {
    for (const [ident, scenario] of belonging.get(_pairKey(spec.path, athlos)) ?? []) {
      if (!covered.has(_pairKey(spec.path, ident))) {
        run.report.add("step-missing", spec.path, scenario.line, {
          id: ident,
          athlos,
          athlos_file: steps.file,
          step: _stepText(spec, ident, _families(tagging).length > 1),
        });
      }
    }
  }
}

/**
 * The specifications whose scenario an `R` step names, and whether the id is ambiguous between two families.
 *
 * A delta and its specification are one family; within one, the delta's scenario is the one named (R8.1).
 * @param {Step} step
 * @param {string} athlos
 * @param {readonly Spec[]} tagging
 * @param {ReadonlyMap<string, ReadonlyMap<string, Scenario>>} belonging
 * @returns {{matches: Spec[], ambiguous: boolean}}
 */
function _stepMatches(step, athlos, tagging, belonging) {
  const pool = tagging.filter((spec) => !step.spec || spec.family === step.spec);
  let matches = pool.filter((spec) => belonging.get(_pairKey(spec.path, athlos))?.has(step.scenario));
  if (matches.length > 1 && _families(matches).length === 1) {
    const deltas = matches.filter((spec) => spec.delta);
    matches = deltas.length > 0 ? deltas : matches;
  }
  return { matches, ambiguous: !step.spec && _families(tagging).length > 1 };
}

/**
 * What the check of one athlos's steps works with.
 * @typedef {object} StepContext
 * @property {Run} run
 * @property {AthlosSteps} steps
 * @property {readonly Spec[]} tagging
 * @property {ReadonlyMap<string, ReadonlyMap<string, Scenario>>} belonging
 * @property {Set<string>} covered
 * @property {Set<string>} checked
 * @property {ReadonlyMap<string, ReadonlyMap<number, ReadonlySet<string>>>} names
 */

/**
 * One `R` step against the specifications that tag its athlos.
 * @param {StepContext} context
 * @param {Step} step
 */
function _checkStepOf(context, step) {
  const { run, steps, tagging, belonging, covered, names } = context;
  const athlos = steps.athlos;
  const { matches, ambiguous } = _stepMatches(step, athlos, tagging, belonging);
  if (ambiguous) {
    const choices = _choices(step, tagging);
    run.report.add("step-ambiguous", steps.file, step.line, { step: step.text, athlos, choices });
  } else if (matches.length === 0) {
    run.report.add("step-unknown", steps.file, step.line, { step: step.text, athlos });
  }
  for (const spec of matches) {
    covered.add(_pairKey(spec.path, step.scenario));
  }
  _checkStepName(run, steps, step, ambiguous ? [] : matches, names);
  if (step.checked && matches.length === 1 && !ambiguous) {
    _markChecked(context, step, matches[0]);
  }
}

/**
 * A checked step: its scenario's test is now required, and its specification must be accepted.
 * @param {StepContext} context
 * @param {Step} step
 * @param {Spec} spec
 */
function _markChecked(context, step, spec) {
  context.checked.add(_pairKey(spec.path, step.scenario));
  if (spec.stage !== "accepted" && spec.stage !== "landed") {
    context.run.report.add("step-unaccepted", context.steps.file, step.line, {
      step: step.text,
      athlos: context.steps.athlos,
      spec: spec.path,
      where: _where(spec),
      stage: spec.stage || "without a stage",
    });
  }
}

/**
 * Run the rules that read plans; return the `(spec path, scenario id)` pairs whose step is checked.
 * @param {Run} run
 * @returns {Set<string>}
 */
function _checkPlans(run) {
  /** @type {Set<string>} */
  const checked = new Set();
  if (run.plans === null) {
    run.report.add("plans-skipped", "", 0, { root: run.report.display(ergonRoot(run.root)) });
    return checked;
  }
  /** @type {Map<string, Spec[]>} */
  const tagging = new Map();
  for (const spec of run.specs) {
    for (const [athlos, line] of taggedAthloses(spec)) {
      tagging.set(athlos, [...(tagging.get(athlos) ?? []), spec]);
      if (!run.plans.declared.has(athlos)) {
        run.report.add("athlos-unknown", spec.path, line, { athlos });
      }
    }
  }
  const belonging = _belonging(run);
  const names = _familyNames(run.specs);
  for (const steps of run.plans.athloses) {
    _checkOneAthlos(run, steps, tagging.get(steps.athlos) ?? [], { belonging, checked, names });
  }
  return checked;
}

// --------------------------------------------------------------------------------------
// citations: a requirement's token written in prose (R15.3)
// --------------------------------------------------------------------------------------

/**
 * One citation `<subject>#R<n>[.<m>]-<name>` in a Markdown file, outside code spans and fenced blocks.
 *
 * `prefix` is the subject as written (`x`, `x.spec.md`, `docs/specs/x.spec.md`), `subject` the specification it
 * names (`x`), `sub` the scenario part (`.3` or `""`), `start` and `end` the columns of the name.
 * @typedef {{readonly line: number, readonly prefix: string, readonly subject: string, readonly number: number, readonly sub: string, readonly name: string, readonly start: number, readonly end: number}} Citation
 */

/**
 * The citation as written.
 * @param {Citation} citation
 * @returns {string}
 */
function _written(citation) {
  return `${citation.prefix}#R${citation.number}${citation.sub}-${citation.name}`;
}

/**
 * `path.resolve()`: the real path, or the absolute one when it does not exist.
 * @param {string} path
 * @returns {string}
 */
function _realPath(path) {
  try {
    return fs.realpathSync(path);
  } catch {
    return posix.resolve(path);
  }
}

/**
 * Whether `path` is a folder a walk lists among its folders (a symbolic link to one is listed, not entered).
 * @param {fs.Dirent} entry
 * @param {string} path
 * @returns {boolean}
 */
function _listsAsFolder(entry, path) {
  if (!entry.isSymbolicLink()) {
    return entry.isDirectory();
  }
  try {
    return fs.statSync(path).isDirectory();
  } catch {
    return false;
  }
}

/**
 * The Markdown files whose citations the check reads, sorted by their path from the project root.
 *
 * The project tree without hidden folders (`.git`, `.ergon`, `.worktrees`), `node_modules` and the dev
 * root's point-in-time records — `reviews/`, `experiments/`, `archive/` (§4.3 rule 3).
 * @param {string} projectRoot
 * @returns {string[]}
 */
function citationFiles(projectRoot) {
  const dev = _realPath(aitnaRoot(projectRoot));
  const skipped = new Set(CITATION_SKIPPED.map((name) => pyPath(dev, name)));
  /** @type {string[]} */
  const found = [];
  /** @param {string} here */
  const walk = (here) => {
    let entries;
    try {
      entries = fs.readdirSync(here, { withFileTypes: true });
    } catch {
      return;
    }
    /** @type {string[]} */
    const folders = [];
    for (const entry of entries) {
      const own = pyPath(here, entry.name);
      if (!_listsAsFolder(entry, own)) {
        if (entry.name.endsWith(".md")) {
          found.push(own);
        }
      } else if (
        !entry.isSymbolicLink() &&
        !entry.name.startsWith(".") &&
        entry.name !== "node_modules" &&
        !skipped.has(_realPath(own))
      ) {
        folders.push(own);
      }
    }
    for (const folder of folders) {
      walk(folder);
    }
  };
  walk(projectRoot);
  return found
    .map((path) => /** @type {[string, string]} */ ([relativeTo(path, projectRoot) ?? path, path]))
    .sort((left, right) => codePointCompare(left[0], right[0]))
    .map(([, path]) => path);
}

/**
 * The matches of `pattern` (global) in `line` that start outside its code spans (examples are not checked).
 * @param {RegExp} pattern
 * @param {string} line
 * @returns {RegExpExecArray[]}
 */
function _proseMatches(pattern, line) {
  const spans = [...line.matchAll(CODE_SPAN)].map((found) => [found.index, found.index + found[0].length]);
  return [...line.matchAll(pattern)].filter(
    (found) => !spans.some(([low, high]) => low <= found.index && found.index < high),
  );
}

/**
 * Every citation of `text` outside code spans and fenced blocks, in order.
 * @param {string} text
 * @returns {Citation[]}
 */
function citations(text) {
  /** @type {Citation[]} */
  const found = [];
  for (const [number, line] of visibleLines(text)) {
    for (const match of _proseMatches(CITATION, line)) {
      const prefix = match[1];
      const subject = posix
        .basename(prefix)
        .replace(/\.md$/u, "")
        .replace(/\.spec$/u, "");
      const start = match.index + match[0].length - match[4].length;
      found.push({
        line: number,
        prefix,
        subject,
        number: pyInt(match[2]),
        sub: match[3] ? `.${match[3]}` : "",
        name: match[4],
        start,
        end: start + match[4].length,
      });
    }
  }
  return found;
}

/**
 * The text of a Markdown file as a tolerant reader takes it: invalid bytes replaced, newlines universal.
 * @param {string} path
 * @returns {string}
 */
function _lenientText(path) {
  return fs.readFileSync(path).toString("utf8").replace(/\r\n?/gu, "\n");
}

/**
 * What the specifications hold for citations: numbers and names by subject, and each number's own name.
 * @typedef {{readonly numbers: ReadonlyMap<string, ReadonlySet<number>>, readonly names: ReadonlyMap<string, ReadonlySet<string>>, readonly own: ReadonlyMap<string, string>}} Known
 */

/**
 * @param {string} subject
 * @param {number} number
 * @returns {string}
 */
function _subjectKey(subject, number) {
  return `${subject}\u0000${number}`;
}

/**
 * @param {Iterable<Spec>} specs
 * @returns {Known}
 */
function _known(specs) {
  /** @type {Map<string, Set<number>>} */
  const numbers = new Map();
  /** @type {Map<string, Set<string>>} */
  const names = new Map();
  /** @type {Map<string, string>} */
  const own = new Map();
  const ordered = [...specs].sort(
    (left, right) =>
      Number(Boolean(left.delta)) - Number(Boolean(right.delta)) || codePointCompare(left.path, right.path),
  );
  for (const spec of ordered) {
    const subject = _subject(spec);
    for (const requirement of spec.requirements) {
      numbers.set(subject, (numbers.get(subject) ?? new Set()).add(requirement.number));
      if (_named(requirement)) {
        const key = _subjectKey(subject, requirement.number);
        names.set(key, (names.get(key) ?? new Set()).add(requirement.name));
        if (!own.has(key)) {
          own.set(key, requirement.name);
        }
      }
    }
  }
  return { numbers, names, own };
}

/**
 * A citation whose name is not its requirement's fails; one of an unknown specification is a warning (R15.3).
 * @param {Run} run
 */
function _checkCitations(run) {
  const known = _known(run.specs);
  for (const path of citationFiles(run.root)) {
    const shown = run.report.display(path);
    for (const citation of citations(_lenientText(path))) {
      const key = _subjectKey(citation.subject, citation.number);
      const held = known.numbers.get(citation.subject);
      const names = known.names.get(key);
      if (held === undefined) {
        const why = `no specification the record names is ${citation.subject}`;
        run.report.add("citation-unknown", shown, citation.line, { citation: _written(citation), why });
      } else if (!held.has(citation.number)) {
        const why = `${citation.subject} holds no R${citation.number}`;
        run.report.add("citation-unknown", shown, citation.line, { citation: _written(citation), why });
      } else if (names !== undefined && !resolveName(citation.name, names)) {
        const own = /** @type {string} */ (known.own.get(key));
        run.report.add("citation-name", shown, citation.line, {
          citation: _written(citation),
          number: citation.number,
          subject: citation.subject,
          name: own,
          token: `${citation.prefix}#R${citation.number}${citation.sub}-${own}`,
        });
      }
    }
  }
}

// --------------------------------------------------------------------------------------
// show: where each step of an athlos stands
// --------------------------------------------------------------------------------------

/**
 * One step of an athlos as `show` prints it: its label, its derived state and, when failing, why.
 *
 * `requirement` is the line of the requirement its scenario belongs to, its token and then its title
 * (`R2-keeps-ground — Title`), or `""` for a free-text step or one that names no single scenario.
 * @typedef {{readonly step: string, readonly state: string, readonly reason: string, readonly requirement: string}} StepState
 */

/**
 * Why the test of `scenario` is not there, in the check's own words, or `""` when it is.
 * @param {Run} run
 * @param {Spec} spec
 * @param {Scenario} scenario
 * @returns {string}
 */
function _scenarioProblem(run, spec, scenario) {
  if (scenario.references.length === 0) {
    return run.report.texts.show.reasons.no_test;
  }
  const scratch = new Report(run.report.texts, run.root);
  const probe = { ...run, report: scratch };
  for (const reference of scenario.references) {
    _checkReference(probe, spec, scenario, reference, true);
  }
  const problems = scratch.findings.filter((item) => item.severity === "error").map((item) => item.message);
  return problems[0] ?? "";
}

/**
 * `<token> — <title>`, how the tools print a requirement and an athlos alike (§4.3 rule 5), or the token.
 * @param {Record<string, any>} showTexts
 * @param {string} token
 * @param {string} title
 * @returns {string}
 */
function _titleLine(showTexts, token, title) {
  return title ? fill(showTexts.title_line, { token, title }) : token;
}

/**
 * The derived state of one step (D-A89-STATE (a)): checked with its test there is `done`, never stored.
 * @param {Run} run
 * @param {AthlosSteps} steps
 * @param {Step} step
 * @param {readonly Spec[]} tagging
 * @param {ReadonlyMap<string, ReadonlyMap<string, Scenario>>} belonging
 * @returns {StepState}
 */
function _stepState(run, steps, step, tagging, belonging) {
  const { state: states, reasons } = run.report.texts.show;
  if (!step.scenario) {
    return { step: step.text, state: step.checked ? states.done : states.open, reason: "", requirement: "" };
  }
  const named = step.name ? `${step.scenario}-${step.name}` : step.scenario;
  const label = step.spec ? `${step.spec}#${named}` : named;
  const { matches, ambiguous } = _stepMatches(step, steps.athlos, tagging, belonging);
  if (ambiguous) {
    const choices = _choices(step, tagging);
    const reason = fill(reasons.ambiguous, { athlos: steps.athlos, choices });
    return { step: label, state: states.failing, reason, requirement: "" };
  }
  if (matches.length !== 1) {
    const reason = fill(reasons.no_scenario, { athlos: steps.athlos });
    return { step: label, state: states.failing, reason, requirement: "" };
  }
  const spec = matches[0];
  const number = _requirementNumber(step.scenario);
  const requirement = spec.requirements.find((item) => item.number === number);
  const heading = requirement
    ? _titleLine(run.report.texts.show, requirementToken(requirement), requirement.title)
    : "";
  if (!step.checked) {
    return { step: label, state: states.open, reason: "", requirement: heading };
  }
  const scenario = /** @type {ReadonlyMap<string, Scenario>} */ (belonging.get(_pairKey(spec.path, steps.athlos))).get(
    step.scenario,
  );
  return _checkedState(run, label, spec, /** @type {Scenario} */ (scenario), heading);
}

/**
 * The state of a checked step whose scenario is known: failing when the specification is not accepted or the
 * test is not there, else done.
 * @param {Run} run
 * @param {string} label
 * @param {Spec} spec
 * @param {Scenario} scenario
 * @param {string} heading
 * @returns {StepState}
 */
function _checkedState(run, label, spec, scenario, heading) {
  const { state: states, reasons } = run.report.texts.show;
  if (spec.stage !== "accepted" && spec.stage !== "landed") {
    const reason = fill(reasons.unaccepted, { spec: spec.path, stage: spec.stage || "without a stage" });
    return { step: label, state: states.failing, reason, requirement: heading };
  }
  const problem = _scenarioProblem(run, spec, scenario);
  return { step: label, state: problem ? states.failing : states.done, reason: problem, requirement: heading };
}

/**
 * `A89.2-spec-carriers`, an athlos's token from its id and its file's name, or the id while it has no name.
 * @param {string} athlos
 * @param {string} name
 * @returns {string}
 */
function athlosToken(athlos, name) {
  return name ? `${athlos}-${name}` : athlos;
}

/**
 * The run and the steps of `athlos`.
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @param {string} athlos
 * @param {{plans?: (projectRoot: string, report: Report) => Plans | null}} options
 * @returns {{run: Run, steps: AthlosSteps}}
 * @throws {SpecError} no open athlos has these steps
 */
function _showRun(projectRoot, texts, athlos, { plans = readPlans }) {
  const report = new Report(texts, projectRoot);
  const run = _openRun(projectRoot, texts, report, plans);
  const found = (run.plans?.athloses ?? []).filter((item) => item.athlos === athlos);
  if (found.length === 0) {
    throw new SpecError(fill(texts.errors.show_unknown, { athlos, root: report.display(ergonRoot(projectRoot)) }));
  }
  return { run, steps: found[0] };
}

/**
 * The first line `show` prints: the athlos's token, then its plan line's title (`A9.1-demo — the demo`).
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @param {string} athlos
 * @param {{plans?: (projectRoot: string, report: Report) => Plans | null}} [options]
 * @returns {string}
 * @throws {RecordError} the project's record does not parse
 * @throws {SpecError} the record's values are unusable, or no open athlos has these steps
 */
export function showHeading(projectRoot, texts, athlos, { plans = readPlans } = {}) {
  const { steps } = _showRun(projectRoot, texts, athlos, { plans });
  return _titleLine(texts.show, athlosToken(athlos, steps.name), steps.title);
}

/**
 * The state of every step of `athlos`, in the order of its `ATHLOS.md`. The tests are not run.
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @param {string} athlos
 * @param {{plans?: (projectRoot: string, report: Report) => Plans | null}} [options]
 * @returns {StepState[]}
 * @throws {RecordError} the project's record does not parse
 * @throws {SpecError} the record's values are unusable, or no open athlos has these steps
 */
export function show(projectRoot, texts, athlos, { plans = readPlans } = {}) {
  const { run, steps } = _showRun(projectRoot, texts, athlos, { plans });
  const tagging = run.specs.filter((spec) => taggedAthloses(spec).has(athlos));
  const belonging = _belonging(run);
  return steps.steps.map((step) => _stepState(run, steps, step, tagging, belonging));
}

/**
 * The lines `show` prints: the athlos's heading, the steps, then one summary.
 *
 * Each requirement's line stands before its first step, and again wherever the requirement changes.
 * @param {readonly StepState[]} states
 * @param {string} athlos
 * @param {SpecTexts} texts
 * @param {string} [heading]
 * @returns {string[]}
 */
export function showLines(states, athlos, texts, heading = "") {
  const showTexts = texts.show;
  const lines = heading ? [heading] : [];
  let shown = "";
  for (const item of states) {
    if (item.requirement && item.requirement !== shown) {
      lines.push(item.requirement);
      shown = item.requirement;
    }
    lines.push(
      fill(item.reason ? showTexts.line_reason : showTexts.line, {
        step: item.step,
        state: item.state,
        reason: item.reason,
      }),
    );
  }
  /** @type {Record<string, number>} */
  const counts = {};
  for (const [name, label] of Object.entries(showTexts.state)) {
    counts[name] = states.filter((item) => item.state === label).length;
  }
  lines.push(fill(showTexts.summary, { athlos, ...counts }));
  return lines;
}

// --------------------------------------------------------------------------------------
// verify: the unit tests of an athlos's scenarios, run through the project's runner
// --------------------------------------------------------------------------------------

/**
 * One step of an athlos as `verify` reports it: its label, its state and, when there is one, why.
 *
 * `requirement` is the line of the requirement its scenario belongs to, as `StepState` carries it; `checked`
 * says whether the step is checked, which decides whether a `fail` changes the exit. `command` and `output`
 * are the runner's command (`shlex.join`) and its captured output, shown under a `fail`.
 * @typedef {{readonly step: string, readonly state: string, readonly reason: string, readonly requirement: string, readonly checked: boolean, readonly command: string, readonly output: string}} VerifyState
 */

/**
 * The answer of one run, shaped after `subprocess.CompletedProcess`: the exit status, the signal that ended
 * it, the symbolic errno of a start failure (`"ENOENT"`, `"EACCES"`, `"ETIMEDOUT"`) and the merged output.
 * @typedef {{status: number | null, signal: string | null, errorCode: string | null, output: string}} RunResult
 */

/**
 * The seconds the outer `spawnSync` waits beyond a run's limit for the wrapper below to end.
 */
const _GROUP_RUN_MARGIN_S = 30;

/**
 * The wrapper a run goes through on POSIX, run by `process.execPath -e`: `spawnSync` cannot start a process
 * group, so the wrapper starts the runner detached, in a group of its own, and kills that whole group when the
 * runner ends, its limit passes or the terminal interrupts (Ctrl-C does not reach a detached group), then
 * writes the outcome — the status, the signal, a start error's code or `ETIMEDOUT` — to the file it is given.
 * Arguments: the outcome file, the limit in milliseconds, the runner's argv.
 * A child that left the group on its own (`setsid`, a daemon) is out of reach of a group kill; on Windows there
 * is no group and only the runner is killed (`_subprocessRun`).
 */
const _GROUP_RUN = `
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const [outcomeFile, limit, program, ...args] = process.argv.slice(1);
let timedOut = false;
const killGroup = (pid) => { try { process.kill(-pid, "SIGKILL"); } catch {} };
const report = (outcome) => { fs.writeFileSync(outcomeFile, JSON.stringify(outcome)); process.exit(0); };
const child = spawn(program, args, { detached: true, stdio: ["ignore", 1, 2] });
child.on("error", (error) => report({ status: null, signal: null, errorCode: error.code ?? "EIO" }));
const timer = setTimeout(() => { timedOut = true; killGroup(child.pid); }, Number(limit));
for (const name of ["SIGINT", "SIGTERM", "SIGHUP"]) {
  process.on(name, () => { killGroup(child.pid); process.exit(1); });
}
child.on("exit", (status, signal) => {
  clearTimeout(timer);
  killGroup(child.pid);
  report(timedOut ? { status: null, signal: "SIGKILL", errorCode: "ETIMEDOUT" } : { status, signal, errorCode: null });
});
`;

/**
 * One scenario's run through the project's runner; the default `run` of `verify`. stdout and stderr go to
 * one file in the order written (Python's `stderr=STDOUT`), read as Python reads it: UTF-8 with each bad
 * byte replaced, then universal newlines.
 * @param {readonly string[]} argv
 * @param {string} cwd
 * @param {number} timeoutS
 * @returns {RunResult}
 */
function _subprocessRun(argv, cwd, timeoutS) {
  const folder = fs.mkdtempSync(pyPath(os.tmpdir(), "akmon-spec-verify-"));
  const file = pyPath(folder, "output.log");
  const outcomeFile = pyPath(folder, "outcome.json");
  const handle = fs.openSync(file, "w+");
  try {
    const done =
      process.platform === "win32"
        ? spawnSync(/** @type {string} */ (argv[0]), argv.slice(1), {
            cwd,
            stdio: ["ignore", handle, handle],
            timeout: timeoutS * 1000,
            killSignal: "SIGKILL",
          })
        : spawnSync(process.execPath, ["-e", _GROUP_RUN, outcomeFile, String(timeoutS * 1000), ...argv], {
            cwd,
            stdio: ["ignore", handle, handle],
            timeout: (timeoutS + _GROUP_RUN_MARGIN_S) * 1000,
            killSignal: "SIGKILL",
          });
    const output = universalNewlines(
      /** @type {TextDecoder} */ (new TextDecoder("utf-8", { ignoreBOM: true })).decode(fs.readFileSync(file)),
    );
    if (process.platform !== "win32" && fs.existsSync(outcomeFile)) {
      const outcome = /** @type {{status: number | null, signal: string | null, errorCode: string | null}} */ (
        JSON.parse(fs.readFileSync(outcomeFile, "utf8"))
      );
      return { ...outcome, output };
    }
    const error = /** @type {{code?: unknown}} */ (done.error);
    return {
      status: done.status,
      signal: done.signal,
      errorCode: typeof error?.code === "string" ? error.code : null,
      output,
    };
  } finally {
    fs.closeSync(handle);
    fs.rmSync(folder, { recursive: true, force: true });
  }
}

/**
 * A `unit` reference's target as an argument to the runner: the path from the project root, `::` chain kept.
 * A bare file name is joined with `[test] root` the way `_resolveReference` joins it.
 * @param {Reference} reference
 * @param {string} projectRoot
 * @param {string} testRoot
 * @returns {string}
 */
function _runTarget(reference, projectRoot, testRoot) {
  const cut = reference.target.indexOf("::");
  const pathText = cut < 0 ? reference.target : reference.target.slice(0, cut);
  const chain = cut < 0 ? "" : reference.target.slice(cut);
  const path = _resolveReference(pathText, projectRoot, testRoot);
  return `${displayPath(path, projectRoot)}${chain}`;
}

/**
 * Why a scenario no `unit` test runs: one clause per reference kind, joined by `"; "`.
 * @param {Run} run
 * @param {Scenario} scenario
 * @returns {string}
 */
function _notRunReason(run, scenario) {
  const reasons = run.report.texts.verify.reasons;
  /** @type {string[]} */
  const clauses = [];
  for (const reference of scenario.references) {
    if (reference.kind === "live") {
      const identifier = reference.target === "" ? PLACEHOLDER_ID : reference.target;
      if (MEASUREMENT_ID.test(identifier) && _hasMeasurement(run.measurements, identifier)) {
        clauses.push(fill(reasons.live_measured, { id: identifier }));
      } else {
        clauses.push(fill(reasons.live_missing, { id: identifier, measurements: run.measurementsFile }));
      }
    } else if (reference.kind === "conf") {
      clauses.push(reasons.conf);
    } else if (reference.kind === "twin") {
      clauses.push(reasons.twin);
    }
  }
  return clauses.join("; ");
}

/**
 * One `VerifyState`, its command and output empty until a run fills them.
 * @param {string} step
 * @param {string} state
 * @param {string} reason
 * @param {string} requirement
 * @param {boolean} checked
 * @returns {VerifyState}
 */
function _vstate(step, state, reason, requirement, checked) {
  return { step, state, reason, requirement, checked, command: "", output: "" };
}

/**
 * The state and the `unit` targets of a step whose scenario is resolved: `not run` when the scenario has no
 * `unit` reference, `missing` or `open` when the test is not there, and the targets when it reaches the runner.
 * @param {Run} run
 * @param {Spec} spec
 * @param {Scenario} scenario
 * @param {Step} step
 * @param {string} label
 * @returns {[VerifyState, string[] | null]}
 */
function _verifyRun(run, spec, scenario, step, label) {
  const showTexts = run.report.texts.show;
  const states = run.report.texts.verify.state;
  const number = _requirementNumber(step.scenario);
  const requirement = spec.requirements.find((item) => item.number === number);
  const heading = requirement ? _titleLine(showTexts, requirementToken(requirement), requirement.title) : "";
  const units = scenario.references.filter((reference) => reference.kind === "unit");
  if (units.length === 0) {
    const reason = _notRunReason(run, scenario) || showTexts.reasons.no_test;
    return [_vstate(label, states.not_run, reason, heading, step.checked), null];
  }
  const problem = _scenarioProblem(run, spec, scenario);
  if (problem !== "") {
    return [_vstate(label, step.checked ? states.missing : states.open, problem, heading, step.checked), null];
  }
  const targets = units.map((reference) => _runTarget(reference, run.root, run.config.testRoot));
  return [_vstate(label, states.pass, "", heading, step.checked), targets];
}

/**
 * The state of one step, and the `unit` targets to hand the runner when its scenario reaches one.
 * @param {Run} run
 * @param {AthlosSteps} steps
 * @param {Step} step
 * @param {readonly Spec[]} tagging
 * @param {ReadonlyMap<string, ReadonlyMap<string, Scenario>>} belonging
 * @returns {[VerifyState, string[] | null]}
 */
function _verifyStep(run, steps, step, tagging, belonging) {
  const showTexts = run.report.texts.show;
  const states = run.report.texts.verify.state;
  if (!step.scenario) {
    return [_vstate(step.text, states.not_run, run.report.texts.verify.reasons.free_text, "", step.checked), null];
  }
  const named = step.name ? `${step.scenario}-${step.name}` : step.scenario;
  const label = step.spec ? `${step.spec}#${named}` : named;
  const { matches, ambiguous } = _stepMatches(step, steps.athlos, tagging, belonging);
  if (ambiguous) {
    const choices = _choices(step, tagging);
    const reason = fill(showTexts.reasons.ambiguous, { athlos: steps.athlos, choices });
    return [_vstate(label, states.not_run, reason, "", step.checked), null];
  }
  if (matches.length !== 1) {
    const reason = fill(showTexts.reasons.no_scenario, { athlos: steps.athlos });
    return [_vstate(label, states.not_run, reason, "", step.checked), null];
  }
  const spec = matches[0];
  const scenario = /** @type {Scenario} */ (
    /** @type {ReadonlyMap<string, Scenario>} */ (belonging.get(_pairKey(spec.path, steps.athlos))).get(step.scenario)
  );
  return _verifyRun(run, spec, scenario, step, label);
}

/**
 * One scenario's run: `[state, reason, command, output]`, its timeout and start failure named.
 * @param {(argv: readonly string[], cwd: string, timeoutS: number) => RunResult} run
 * @param {string[]} argv
 * @param {string} root
 * @param {Record<string, any>} verifyTexts
 * @returns {[string, string, string, string]}
 */
function _runOne(run, argv, root, verifyTexts) {
  const command = shlexJoin(argv);
  const done = run(argv, root, verifyTexts.timeout_s);
  if (done.errorCode === "ETIMEDOUT") {
    const reason = fill(verifyTexts.reasons.timed_out, { timeout: String(verifyTexts.timeout_s) });
    return [verifyTexts.state.fail, reason, command, ""];
  }
  if (done.errorCode !== null) {
    const reason = fill(verifyTexts.reasons.no_program, { program: argv[0] ?? "", code: done.errorCode });
    return [verifyTexts.state.fail, reason, command, ""];
  }
  if (done.status === 0) {
    return [verifyTexts.state.pass, "", command, ""];
  }
  if (done.signal !== null) {
    const reason = fill(verifyTexts.reasons.killed, {
      signal: String(os.constants.signals[/** @type {keyof typeof os.constants.signals} */ (done.signal)]),
    });
    return [verifyTexts.state.fail, reason, command, done.output];
  }
  return [verifyTexts.state.fail, "", command, done.output];
}

/**
 * The last `count` lines of `output`, trailing blank lines dropped.
 * @param {string} output
 * @param {number} count
 * @returns {string[]}
 */
function _tail(output, count) {
  const lines = output.split("\n");
  while (lines.length > 0 && (lines.at(-1) ?? "").trim() === "") {
    lines.pop();
  }
  return count === 0 ? [] : lines.slice(-count);
}

/**
 * The state of every step of `athlos`, its `unit` tests run through the project's runner (design §5.2).
 *
 * `[test].runner` of the record, split with `shlexSplit`, carries each scenario's `unit` targets as
 * arguments; one run per scenario in the project root, a run over `verify.timeout_s` is killed and fails.
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @param {string} athlos
 * @param {{run?: (argv: readonly string[], cwd: string, timeoutS: number) => RunResult}} [options]
 * @returns {VerifyState[]}
 * @throws {RecordError} the project's record does not parse
 * @throws {SpecError} the record's values are unusable, no open athlos has these steps, or the athlos has a
 *   scenario to run and the record names no `[test].runner` or one that cannot be read
 */
export function verify(projectRoot, texts, athlos, { run = _subprocessRun } = {}) {
  const { run: loaded, steps } = _showRun(projectRoot, texts, athlos, { plans: readPlans });
  const verifyTexts = texts.verify;
  const tagging = loaded.specs.filter((spec) => taggedAthloses(spec).has(athlos));
  const belonging = _belonging(loaded);
  /** @type {VerifyState[]} */
  const states = [];
  /** @type {Array<[number, string[]]>} */
  const plans = [];
  for (const step of steps.steps) {
    const [state, targets] = _verifyStep(loaded, steps, step, tagging, belonging);
    if (targets !== null) {
      plans.push([states.length, targets]);
    }
    states.push(state);
  }
  const record = displayPath(recordPath(projectRoot), projectRoot);
  /** @type {string[]} */
  const words = [];
  if (plans.length > 0) {
    // the runner is read once, before any run, and only when a scenario reaches one
    try {
      words.push(...shlexSplit(loaded.config.runner));
    } catch (exc) {
      throw new SpecError(
        fill(texts.errors.runner_unparsable, {
          record,
          runner: loaded.config.runner,
          why: /** @type {Error} */ (exc).message,
        }),
      );
    }
    if (words.length === 0) {
      // a runner of no words is no runner
      throw new SpecError(fill(texts.errors.verify_no_runner, { record }));
    }
  }
  for (const [position, targets] of plans) {
    const [state, reason, command, output] = _runOne(run, [...words, ...targets], loaded.root, verifyTexts);
    states[position] = { ...states[position], state, reason, command, output };
  }
  return states;
}

/**
 * The lines `verify` prints: the athlos's heading, the steps, a `fail`'s command and output tail, the summary.
 *
 * Each requirement's line stands before its first step, and again wherever the requirement changes, as
 * `showLines` prints it.
 * @param {readonly VerifyState[]} states
 * @param {string} athlos
 * @param {SpecTexts} texts
 * @param {string} [heading]
 * @returns {string[]}
 */
export function verifyLines(states, athlos, texts, heading = "") {
  const verifyTexts = texts.verify;
  const lines = heading ? [heading] : [];
  let shown = "";
  for (const item of states) {
    if (item.requirement !== "" && item.requirement !== shown) {
      lines.push(item.requirement);
      shown = item.requirement;
    }
    lines.push(
      fill(item.reason !== "" ? verifyTexts.line_reason : verifyTexts.line, {
        step: item.step,
        state: item.state,
        reason: item.reason,
      }),
    );
    if (item.state === verifyTexts.state.fail && item.command !== "") {
      lines.push(...[item.command, ..._tail(item.output, verifyTexts.tail_lines)].map((line) => `    ${line}`));
    }
  }
  /** @type {Record<string, number>} */
  const counts = {};
  for (const [name, label] of Object.entries(verifyTexts.state)) {
    counts[name] = states.filter((item) => item.state === label).length;
  }
  lines.push(fill(verifyTexts.summary, { athlos, ...counts }));
  return lines;
}

// --------------------------------------------------------------------------------------
// land: an athlos's requirements become the contract
// --------------------------------------------------------------------------------------

const SPEC_SUFFIX = ".spec.md";
const HEADING = /^#{1,6}\s/u;
const FENCE = "```";
const STAGE_ACCEPTED = /Stage:\s*accepted/u;

/**
 * A requirement block (its number and lines); number 0 is the text between requirements.
 * @typedef {{number: number, lines: string[]}} Segment
 */

/**
 * What landing one athlos does: the lines that preview it, the files it writes and deletes, what blocks it.
 * @typedef {object} Landing
 * @property {string} athlos
 * @property {readonly string[]} lines
 * @property {readonly (readonly [string, string])[]} writes
 * @property {readonly string[]} deletes
 * @property {readonly string[]} blockers
 * @property {readonly string[]} specs
 * @property {readonly string[]} paths
 */

/**
 * @param {string} line
 * @returns {boolean} whether the line is the summary table's header or a heading, which end a requirement block
 */
function _endsBlock(line) {
  return TABLE_HEADER.test(line) || HEADING.test(line);
}

/**
 * `text` as requirement blocks and the text between them; joining the lines with newlines gives `text`.
 * @param {string} text
 * @returns {Segment[]}
 */
function _segments(text) {
  /** @type {Segment[]} */
  const segments = [];
  let number = 0;
  /** @type {string[]} */
  let current = [];
  let fenced = false;
  for (const line of text.split("\n")) {
    const fence = line.trim().startsWith(FENCE);
    fenced = fenced !== fence;
    const head = fenced || fence ? null : REQUIREMENT_HEAD.exec(line);
    const closes = !(fenced || fence) && number !== 0 && _endsBlock(line);
    if (head !== null || closes) {
      segments.push({ number, lines: current });
      number = head === null ? 0 : pyInt(head[1]);
      current = [];
    }
    current.push(line);
  }
  segments.push({ number, lines: current });
  return segments.filter((segment) => segment.lines.length > 0);
}

/**
 * @param {readonly Segment[]} segments
 * @returns {string}
 */
function _joined(segments) {
  return segments.flatMap((segment) => segment.lines).join("\n");
}

/**
 * The lines of a requirement block with its heading cut to `### R<n>-<name> — <title> · ground <decision> · <athloses>`.
 *
 * The ground stays (D-A89-LAND-GROUND (a), R14): `ADDED (<decision>)` becomes `ground <decision>`; a line with no
 * ground has none to keep.
 * @param {readonly string[]} lines
 * @returns {string[]}
 */
function _landedHead(lines) {
  const head = REQUIREMENT_HEAD.exec(lines[0]);
  const body = head === null ? null : REQUIREMENT_BODY.exec(head[3]);
  if (head === null || body === null) {
    return [...lines];
  }
  const requirement = parseRequirement(pyInt(head[1]), 0, lines[0], head[3], head[2]);
  if (!requirement.marker) {
    return [...lines];
  }
  const ground = requirement.ground ? ` · ground ${requirement.ground}` : "";
  const athloses = requirement.athlosText ? ` · ${requirement.athlosText}` : "";
  const token = requirementToken(requirement);
  return [`### ${token} — ${splitTopLevel(body[1])[0]}${ground}${athloses}`, ...lines.slice(1)];
}

/**
 * `lines` ending with a blank line, so the block after it starts apart.
 * @param {readonly string[]} lines
 * @returns {string[]}
 */
function _blankEnded(lines) {
  return lines[lines.length - 1] === "" ? [...lines] : [...lines, ""];
}

/**
 * `ADDED`, `MODIFIED` or `REMOVED`: the first word of a marker.
 * @param {string} marker
 * @returns {string}
 */
function _markerKind(marker) {
  return marker.split(" ", 1)[0];
}

/**
 * The statement a `MODIFIED` or `REMOVED` marker names, or `""` for `ADDED`.
 * @param {string} marker
 * @returns {string}
 */
function _markerStatement(marker) {
  const match = MARKER.exec(marker);
  return match !== null && match[1] !== "ADDED" ? (match[2] ?? "") : "";
}

/**
 * Whether the requirement is the athlos's own: in its heading's groups or through one of its scenarios (R6.11).
 * @param {Spec} spec
 * @param {Requirement} requirement
 * @param {string} athlos
 * @returns {boolean}
 */
function _taggedWith(spec, requirement, athlos) {
  return (
    requirement.groups.some((group) => group.includes(athlos)) ||
    spec.scenarios.some(
      (scenario) => scenario.requirement === requirement.number && scenarioAthloses(spec, scenario).includes(athlos),
    )
  );
}

/**
 * @param {readonly Segment[]} segments
 * @param {number} number
 * @returns {number}
 */
function _positionOf(segments, number) {
  return segments.findIndex((segment) => segment.number === number);
}

/**
 * Where the block of `number` goes so the blocks stay in number order.
 * @param {readonly Segment[]} segments
 * @param {number} number
 * @returns {number}
 */
function _insertionIndex(segments, number) {
  let before = -1;
  let after = -1;
  segments.forEach((segment, index) => {
    if (segment.number > 0 && segment.number < number) {
      before = index;
    } else if (segment.number > number && after < 0) {
      after = index;
    }
  });
  if (before >= 0) {
    return before + 1;
  }
  return after >= 0 ? after : segments.length;
}

/**
 * `athlos -> the first cell of its row` in the summary table of `text`.
 * @param {string} text
 * @returns {Map<string, string>}
 */
function _tableDescriptions(text) {
  const lines = text.split("\n");
  return new Map(parseSpec("", text).table.map((row) => [row.athlos, lines[row.line - 1].split("|")[1].trim()]));
}

/**
 * `text` with its summary table following the tags: a row that differs is rewritten, a new athlos is added.
 * @param {string} text
 * @param {ReadonlyMap<string, string>} descriptions
 * @returns {string}
 */
function _tableRewritten(text, descriptions) {
  const parsed = parseSpec("", text);
  if (!parsed.tableLine) {
    return text;
  }
  const derived = _athlosRequirements(parsed);
  const rows = new Map(parsed.table.map((row) => [row.line, row]));
  const listed = new Set(parsed.table.map((row) => row.athlos));
  const added = [...derived.keys()].filter((athlos) => !listed.has(athlos)).sort(_compareAthloses);
  const lastRow = Math.max(0, ...rows.keys());
  /** @type {string[]} */
  const out = [];
  text.split("\n").forEach((line, index) => {
    const number = index + 1;
    const row = rows.get(number);
    if (row === undefined || _sameNumbers(row.requirements, derived.get(row.athlos) ?? new Set())) {
      out.push(line); // a row that already says what the tags say keeps its bytes
    } else if (derived.has(row.athlos)) {
      const cells = line.split("|");
      cells[2] = ` ${_requirementText(derived.get(row.athlos) ?? [])} `;
      out.push(cells.join("|"));
    }
    if (number === lastRow) {
      for (const athlos of added) {
        out.push(`| ${descriptions.get(athlos) ?? athlos} | ${_requirementText(derived.get(athlos) ?? [])} |`);
      }
    }
  });
  return out.join("\n");
}

/**
 * The design a specification's header links, from the project root; a sentence when it names none.
 * @param {string} text
 * @param {string} specPath
 * @param {string} projectRoot
 * @returns {string}
 */
function _designOf(text, specPath, projectRoot) {
  const found = DESIGN_LINK.exec(text.split("###", 1)[0]);
  if (found === null) {
    return "the design of this specification";
  }
  const link = found[1].split("#", 1)[0];
  const target = posix.normalize(posix.join(posix.dirname(specPath), link));
  const root = posix.normalize(projectRoot);
  return target.startsWith(`${root}/`) ? target.slice(root.length + 1) : link;
}

/**
 * @param {Record<string, unknown>} values
 * @returns {Record<string, string>}
 */
function _strings(values) {
  return Object.fromEntries(Object.entries(values).map(([name, value]) => [name, String(value)]));
}

/** The landing of one athlos into one specification, built requirement by requirement. */
class SpecLanding {
  /**
   * @param {Spec} spec
   * @param {string} text
   * @param {string} athlos
   * @param {SpecTexts} texts
   * @param {(athlos: string) => boolean} finished whether every step of an athlos is done
   */
  constructor(spec, text, athlos, texts, finished) {
    this.spec = spec;
    this.athlos = athlos;
    this.texts = texts.land;
    this.finished = finished;
    this.segments = _segments(text);
    /** @type {string[]} */
    this.lines = [];
    /** @type {string[]} */
    this.blockers = [];
    /** @type {string[]} */
    this.follows = [];
    /** @type {Set<number>} the numbers of the requirements that leave the file */
    this.removed = new Set();
    this.newText = "";
  }

  /**
   * @param {string} key
   * @param {Record<string, unknown>} values
   * @returns {string}
   */
  _fill(key, values) {
    return fill(this.texts[key], _strings(values));
  }

  /**
   * @param {string} key
   * @param {Record<string, unknown>} values
   */
  reason(key, values) {
    this.blockers.push(fill(this.texts.reason[key], _strings(values)));
  }

  /**
   * @param {number} requirement
   * @param {string} marker
   * @param {string} action
   * @param {Record<string, unknown>} [values]
   */
  _resolved(requirement, marker, action, values = {}) {
    const said = fill(this.texts.action[action], _strings(values));
    this.lines.push(this._fill("line", { spec: this.spec.path, number: requirement, marker, action: said }));
    const statement = _markerStatement(marker);
    if (statement && !this._ownStatement(statement)) {
      this.follows.push(this._fill("follow_statement", { statement, spec: this.spec.path, number: requirement }));
    }
  }

  /**
   * Whether `statement` names this specification as its owner: it is changed in the file, nowhere else.
   * @param {string} statement
   * @returns {boolean}
   */
  _ownStatement(statement) {
    const names = [...statement.matchAll(OTHER_SPEC)].map((match) => posix.basename(match[1]));
    return names.length > 0 && names.every((name) => name === this.spec.stem);
  }

  /**
   * The other athloses a shared requirement waits for: those its scenarios belong to that are not finished.
   * @param {Requirement} requirement
   * @returns {string[]}
   */
  _waitsFor(requirement) {
    return _waitingAthloses(this.spec, requirement, this.athlos, this.finished);
  }

  /**
   * Resolve the markers of the requirements this specification tags with the athlos.
   * A requirement several athloses share keeps its marker until the last of them lands (R6.11).
   */
  resolveInFile() {
    for (const requirement of this.spec.requirements) {
      if (!(requirement.marker && _taggedWith(this.spec, requirement, this.athlos))) {
        continue;
      }
      const waiting = this._waitsFor(requirement);
      if (waiting.length > 0) {
        this.lines.push(
          this._fill("waits", {
            spec: this.spec.path,
            number: requirement.number,
            athloses: waiting.join(", "),
            marker: requirement.marker,
          }),
        );
        continue;
      }
      const index = _positionOf(this.segments, requirement.number);
      if (_markerKind(requirement.marker) === "REMOVED") {
        this.removed.add(requirement.number);
        this.segments.splice(index, 1);
        this._resolved(requirement.number, requirement.marker, "removed");
      } else {
        this.segments[index] = { number: requirement.number, lines: _landedHead(this.segments[index].lines) };
        this._resolved(requirement.number, requirement.marker, "marker_dropped");
      }
    }
  }

  /**
   * Take the requirements of the delta into their places in number order, markers resolved.
   * @param {Spec} delta
   * @param {string} deltaText
   */
  mergeDelta(delta, deltaText) {
    const blocks = new Map(
      _segments(deltaText)
        .filter((segment) => segment.number > 0)
        .map((segment) => [segment.number, segment.lines]),
    );
    const name = posix.basename(delta.path);
    const highest = Math.max(...delta.requirements.map((item) => item.number));
    for (const requirement of [...delta.requirements].sort((left, right) => left.number - right.number)) {
      const lines = _blankEnded(_landedHead(blocks.get(requirement.number) ?? []));
      this._mergeOne(requirement, { lines, name, highest });
    }
  }

  /**
   * One requirement of a delta into its place: added in number order, replacing, or removing the one it names.
   * @param {Requirement} requirement
   * @param {{lines: string[], name: string, highest: number}} delta the requirement's block, the delta's file name, its highest number
   */
  _mergeOne(requirement, delta) {
    const number = requirement.number;
    const kind = requirement.marker ? _markerKind(requirement.marker) : "ADDED";
    const marker = requirement.marker || kind;
    const held = new Set(this.segments.map((segment) => segment.number));
    const values = { delta: delta.name, number, spec: this.spec.path };
    if (kind === "ADDED" && held.has(number)) {
      this.reason("collision", { ...values, free: Math.max(...held, delta.highest) + 1 });
    } else if (kind !== "ADDED" && !held.has(number)) {
      this.reason("missing", values);
    } else if (kind === "ADDED") {
      this.segments.splice(_insertionIndex(this.segments, number), 0, { number, lines: delta.lines });
      this._resolved(number, marker, "merged_added", { delta: delta.name });
    } else if (kind === "REMOVED") {
      this.removed.add(number);
      this.segments.splice(_positionOf(this.segments, number), 1);
      this._resolved(number, marker, "merged_removed", { delta: delta.name });
    } else {
      this.segments[_positionOf(this.segments, number)] = { number, lines: delta.lines };
      this._resolved(number, marker, "merged_modified", { delta: delta.name, number });
    }
  }

  /**
   * Set `newText`: the blocks as edited, the table following the tags, `landed` when no marker is left.
   * @param {string} deltaText
   */
  finish(deltaText) {
    let text = _tableRewritten(_joined(this.segments), _tableDescriptions(deltaText));
    if (text !== _joined(this.segments)) {
      this.lines.push(this._fill("table", { spec: this.spec.path }));
    }
    const parsed = parseSpec(this.spec.path, text);
    const left = parsed.requirements.filter((item) => item.marker).map((item) => `R${item.number}`);
    if (parsed.stage === "accepted" && left.length === 0) {
      const lines = text.split("\n");
      lines[parsed.stageLine - 1] = lines[parsed.stageLine - 1].replace(STAGE_ACCEPTED, "Stage: landed");
      text = lines.join("\n");
      this.lines.push(this._fill("stage_landed", { spec: this.spec.path, stage: parsed.stage }));
    } else if (parsed.stage === "accepted") {
      this.lines.push(this._fill("stage_stays", { spec: this.spec.path, stage: parsed.stage, left: left.join(", ") }));
    }
    this.newText = text;
  }
}

/**
 * The landing of `athlos` into `spec`, or `null` when no marker is tagged with it and no delta exists.
 * @param {string} projectRoot
 * @param {{spec: Spec, delta: Spec | null}} pair
 * @param {string} athlos
 * @param {SpecTexts} texts
 * @param {(athlos: string) => boolean} finished
 * @returns {SpecLanding | null}
 */
function _landOne(projectRoot, { spec, delta }, athlos, texts, finished) {
  const tagged = spec.requirements.some((item) => item.marker && _taggedWith(spec, item, athlos));
  if (!tagged && delta === null) {
    return null;
  }
  const landing = new SpecLanding(spec, readText(pyPath(projectRoot, spec.path)), athlos, texts, finished);
  for (const [held, allowed] of /** @type {[Spec | null, string[]][]} */ ([
    [spec, ["accepted", "landed"]],
    [delta, ["accepted"]],
  ])) {
    if (held !== null && !allowed.includes(held.stage)) {
      landing.reason("unaccepted", { spec: held.path, stage: held.stage || "without a stage" });
    }
  }
  landing.resolveInFile();
  let deltaText = "";
  if (delta !== null) {
    deltaText = readText(pyPath(projectRoot, delta.path));
    landing.mergeDelta(delta, deltaText);
  }
  landing.finish(deltaText);
  return landing;
}

/**
 * Whether every step of `athlos` is done; an athlos with no steps to read is not finished.
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @param {string} athlos
 * @param {{plans?: (projectRoot: string, report: Report) => Plans | null}} options
 * @returns {boolean}
 */
function _isFinished(projectRoot, texts, athlos, options) {
  try {
    return show(projectRoot, texts, athlos, options).every((item) => item.state === texts.show.state.done);
  } catch (exc) {
    if (exc instanceof SpecError) {
      return false;
    }
    throw exc;
  }
}

/**
 * What keeps the athlos from landing: a step that is not done, or no steps to read at all.
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @param {string} athlos
 * @param {{plans?: (projectRoot: string, report: Report) => Plans | null}} options
 * @returns {string[]}
 */
function _stepBlockers(projectRoot, texts, athlos, options) {
  const reasons = texts.land.reason;
  /** @type {StepState[]} */
  let states;
  try {
    states = show(projectRoot, texts, athlos, options);
  } catch (exc) {
    if (exc instanceof SpecError) {
      return [reasons.unknown];
    }
    throw exc;
  }
  const pending = states.filter((item) => item.state !== texts.show.state.done).map((item) => item.step);
  return pending.length > 0 ? [fill(reasons.steps, { steps: pending.join(", ") })] : [];
}

/**
 * What landing `athlos` does, without writing: the specifications and deltas it touches and what blocks it.
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @param {string} athlos
 * @param {{plans?: (projectRoot: string, report: Report) => Plans | null}} [options]
 * @returns {Landing}
 * @throws {RecordError} the project's record does not parse
 * @throws {SpecError} the record's values are unusable, a delta has no specification, or there is nothing to land
 */
export function planLanding(projectRoot, texts, athlos, options = {}) {
  const report = new Report(texts, projectRoot);
  const run = _openRun(projectRoot, texts, report, options.plans ?? readPlans);
  /** @type {Map<string, boolean>} */
  const finishedCache = new Map();
  const finished = (/** @type {string} */ other) => {
    if (!finishedCache.has(other)) {
      finishedCache.set(other, _isFinished(projectRoot, texts, other, options));
    }
    return finishedCache.get(other) === true;
  };
  const suffix = `.${athlos}${DELTA_SUFFIX}`;
  const deltas = new Map(run.specs.filter((spec) => spec.path.endsWith(suffix)).map((spec) => [spec.path, spec]));
  /** @type {{spec: Spec, delta: Spec | null, landing: SpecLanding}[]} */
  const landings = [];
  for (const spec of run.specs) {
    if (spec.path.endsWith(DELTA_SUFFIX)) {
      continue;
    }
    const deltaPath = `${spec.path.slice(0, -SPEC_SUFFIX.length)}${suffix}`;
    const delta = deltas.get(deltaPath) ?? null;
    deltas.delete(deltaPath);
    const landing = _landOne(projectRoot, { spec, delta }, athlos, texts, finished);
    if (landing !== null) {
      landings.push({ spec, delta, landing });
    }
  }
  if (deltas.size > 0) {
    const orphan = [...deltas.keys()][0];
    const specification = `${orphan.slice(0, -suffix.length)}${SPEC_SUFFIX}`;
    throw new SpecError(fill(texts.errors.land_orphan, { delta: orphan, specification }));
  }
  if (landings.length === 0) {
    throw new SpecError(fill(texts.errors.land_nothing, { athlos, delta: `<subject>${suffix}` }));
  }
  return _landingOf(run, texts, athlos, landings, options);
}

const STEP_REQUIREMENT = /^R(\p{Nd}+)/u;

/**
 * `spec path -> numbers of the requirements this landing removes`, a delta's path included.
 * @param {readonly {spec: Spec, delta: Spec | null, landing: SpecLanding}[]} landings
 * @returns {Map<string, Set<number>>}
 */
function _removedNumbers(landings) {
  /** @type {Map<string, Set<number>>} */
  const removed = new Map();
  for (const { spec, delta, landing } of landings) {
    for (const held of [spec, delta]) {
      if (held !== null && landing.removed.size > 0) {
        const numbers = removed.get(held.path) ?? new Set();
        landing.removed.forEach((number) => numbers.add(number));
        removed.set(held.path, numbers);
      }
    }
  }
  return removed;
}

/**
 * The positions of the steps of `steps` that resolve, unambiguously, to a scenario of a removed requirement.
 * @param {Run} run
 * @param {AthlosSteps} steps
 * @param {ReadonlyMap<string, ReadonlySet<number>>} removed
 * @returns {Set<number>}
 */
function _removedStepIndexes(run, steps, removed) {
  const tagging = run.specs.filter((spec) => taggedAthloses(spec).has(steps.athlos));
  const belonging = _belonging(run);
  /** @type {Set<number>} */
  const gone = new Set();
  steps.steps.forEach((step, index) => {
    if (!step.scenario) {
      return; // free text names no scenario
    }
    const { matches, ambiguous } = _stepMatches(step, steps.athlos, tagging, belonging);
    const found = STEP_REQUIREMENT.exec(step.scenario);
    if (matches.length === 1 && !ambiguous && found !== null && removed.get(matches[0].path)?.has(pyInt(found[1]))) {
      gone.add(index);
    }
  });
  return gone;
}

/**
 * The steps of the athlos files whose requirement this landing removes, by athlos file (R6.12).
 * A step that names no scenario, or cannot be resolved to one, is not this landing's to judge.
 * @param {Run} run
 * @param {readonly {spec: Spec, delta: Spec | null, landing: SpecLanding}[]} landings
 * @returns {{steps: AthlosSteps, gone: Set<number>}[]}
 */
function _droppedSteps(run, landings) {
  const removed = _removedNumbers(landings);
  if (removed.size === 0 || run.plans === null) {
    return [];
  }
  return run.plans.athloses
    .map((steps) => ({ steps, gone: _removedStepIndexes(run, steps, removed) }))
    .filter((item) => item.gone.size > 0);
}

/**
 * The athlos files without the dropped step lines, every other byte kept, and the lines that say so.
 * @param {readonly {steps: AthlosSteps, gone: ReadonlySet<number>}[]} dropped
 * @param {SpecTexts} texts
 * @returns {{writes: [string, string][], lines: string[]}}
 */
function _athlosWrites(dropped, texts) {
  const park = parkTexts();
  /** @type {[string, string][]} */
  const writes = [];
  /** @type {string[]} */
  const lines = [];
  for (const { steps, gone } of dropped) {
    writes.push([steps.path, athlosTextWithoutSteps(readText(steps.path), gone, steps.file, park)]);
    for (const index of [...gone].sort((left, right) => left - right)) {
      lines.push(fill(texts.land.step_dropped, { file: steps.file, step: steps.steps[index].text }));
    }
  }
  return { writes, lines };
}

/**
 * @param {Run} run
 * @param {SpecTexts} texts
 * @param {string} athlos
 * @param {readonly {spec: Spec, delta: Spec | null, landing: SpecLanding}[]} landings
 * @param {{plans?: (projectRoot: string, report: Report) => Plans | null}} options
 * @returns {Landing}
 */
function _landingOf(run, texts, athlos, landings, options) {
  const projectRoot = run.root;
  const land = texts.land;
  /** @type {string[]} */
  let lines = [];
  /** @type {string[]} */
  let follows = [];
  const blockers = _stepBlockers(projectRoot, texts, athlos, options);
  /** @type {[string, string][]} */
  const writes = [];
  /** @type {string[]} */
  const deletes = [];
  for (const { spec, delta, landing } of landings) {
    const original = readText(pyPath(projectRoot, spec.path));
    lines.push(...landing.lines);
    if (delta !== null) {
      lines.push(fill(land.delta_deleted, { delta: delta.path, spec: spec.path }));
      deletes.push(pyPath(projectRoot, delta.path));
    }
    const design = _designOf(original, pyPath(projectRoot, spec.path), projectRoot);
    follows.push(...landing.follows, fill(land.follow_design, { design }));
    blockers.push(...landing.blockers);
    writes.push([pyPath(projectRoot, spec.path), landing.newText]);
  }
  const athlosWrites = _athlosWrites(_droppedSteps(run, landings), texts);
  writes.push(...athlosWrites.writes);
  lines.push(...athlosWrites.lines);
  follows = [...new Set(follows)];
  lines.push(...follows, land.follow_documents);
  if (blockers.length > 0) {
    lines.push(fill(land.blocked, { athlos, reasons: blockers.join("; ") }));
  }
  const paths = [
    ...landings.map((item) => item.spec.path),
    ...landings.flatMap((item) => (item.delta === null ? [] : [item.delta.path])),
  ];
  const specs = landings.map((item) => posix.basename(item.spec.path).slice(0, -SPEC_SUFFIX.length));
  lines = [...lines];
  return { athlos, lines, writes, deletes, blockers, specs, paths };
}

/**
 * Write the landing of `athlos`: the specifications and athlos files edited together, then the deltas deleted.
 * The files go through `park`'s `writeFiles`, so a failure leaves every one as it was and the deltas stay. It
 * commits nothing.
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @param {string} athlos
 * @param {{plans?: (projectRoot: string, report: Report) => Plans | null, writeFiles?: (files: readonly (readonly [string, string])[]) => void}} [options]
 * @throws {RecordError} the project's record does not parse
 * @throws {SpecError} the athlos is not ready to land, or there is nothing to land
 */
export function applyLanding(projectRoot, texts, athlos, options = {}) {
  const landing = planLanding(projectRoot, texts, athlos, options);
  if (landing.blockers.length > 0) {
    throw new SpecError(fill(texts.errors.land_blocked, { athlos, reasons: landing.blockers.join("; ") }));
  }
  (options.writeFiles ?? writeFiles)(landing.writes);
  for (const path of landing.deletes) {
    fs.unlinkSync(path);
  }
}

/**
 * The commit to make after a landing, as two lines; the tool never makes it.
 * @param {Landing} landing
 * @param {SpecTexts} texts
 * @returns {string[]}
 */
export function commitLines(landing, texts) {
  return [
    fill(texts.land.commit_add, { paths: landing.paths.join(" ") }),
    fill(texts.land.commit_message, { athlos: landing.athlos, specs: landing.specs.join(", ") }),
  ];
}

// --------------------------------------------------------------------------------------
// rename: a requirement's name rewritten everywhere a person wrote it (R15.6)
// --------------------------------------------------------------------------------------

const RENAME_TARGET = new RegExp(String.raw`^((?:[${WORD}.-]+/)*[${WORD}.-]+)#R(\p{Nd}+)$`, "u");
const HEADING_LEAD = /^###\s+/u;

/**
 * One token to rewrite: the file, the line (from 1), the columns of the text replaced, and the new text.
 * @typedef {{readonly path: string, readonly line: number, readonly start: number, readonly end: number, readonly text: string}} Edit
 */

/**
 * What `rename` prints and writes: the lines, each edited file with its new text, and the old names.
 * @typedef {{readonly lines: readonly string[], readonly writes: readonly (readonly [string, string])[], readonly old: string}} Rename
 */

/**
 * The token of every heading of `R<number>` in the specification and its delta files.
 * @param {Run} run
 * @param {readonly Spec[]} family
 * @param {number} number
 * @param {string} name
 * @returns {Edit[]}
 */
function _headingEdits(run, family, number, name) {
  /** @type {Edit[]} */
  const edits = [];
  for (const spec of family) {
    const path = pyPath(run.root, spec.path);
    const lines = readText(path).split("\n");
    for (const requirement of spec.requirements) {
      const line = lines[requirement.line - 1];
      const head = requirement.number === number ? REQUIREMENT_HEAD.exec(line) : null;
      if (head !== null) {
        const start = /** @type {RegExpExecArray} */ (HEADING_LEAD.exec(line))[0].length;
        const end = start + `R${head[1]}`.length + (head[2] === undefined ? 0 : 1 + head[2].length);
        edits.push({ path, line: requirement.line, start, end, text: `R${number}-${name}` });
      }
    }
  }
  return edits;
}

/**
 * The name of every citation of `<subject>#R<number>` that carries an old name, outside code and archives.
 * @param {Run} run
 * @param {string} subject
 * @param {number} number
 * @param {ReadonlySet<string>} old
 * @param {string} name
 * @returns {Edit[]}
 */
function _citationEdits(run, subject, number, old, name) {
  /** @type {Edit[]} */
  const edits = [];
  for (const path of old.size > 0 ? citationFiles(run.root) : []) {
    for (const citation of citations(_lenientText(path))) {
      const resolved = resolveName(citation.name, old);
      if (citation.subject === subject && citation.number === number && resolved) {
        edits.push({
          path,
          line: citation.line,
          start: citation.start,
          end: citation.start + resolved.length,
          text: name,
        });
      }
    }
  }
  return edits;
}

/**
 * Whether `step` names `R<number>.<m>` with an old name (`resolved`) in an athlos of the family (`mine`).
 * @param {Step} step
 * @param {string} resolved
 * @param {boolean} mine
 * @param {number} number
 * @returns {boolean}
 */
function _stepToRename(step, resolved, mine, number) {
  return Boolean(resolved) && mine && _requirementNumber(step.scenario) === number;
}

/**
 * The name of every step of `R<number>.<m>` written with an old name, bare in an athlos the family tags.
 * @param {Run} run
 * @param {readonly Spec[]} family
 * @param {number} number
 * @param {ReadonlySet<string>} old
 * @param {string} name
 * @returns {Edit[]}
 */
function _stepEdits(run, family, number, old, name) {
  const subject = _subject(family[0]);
  const tagged = new Set(family.flatMap((spec) => [...taggedAthloses(spec).keys()]));
  /** @type {Edit[]} */
  const edits = [];
  for (const steps of run.plans !== null && old.size > 0 ? run.plans.athloses : []) {
    for (const step of steps.steps) {
      const resolved = step.name && step.line ? resolveName(step.name, old) : "";
      const mine = step.spec ? step.spec.replace(/\.spec$/u, "") === subject : tagged.has(steps.athlos);
      if (!_stepToRename(step, resolved, mine, number)) {
        continue;
      }
      const line = readText(steps.path).split("\n")[step.line - 1];
      const start = line.indexOf(`${step.scenario}-${resolved}`) + step.scenario.length + 1;
      edits.push({ path: steps.path, line: step.line, start, end: start + resolved.length, text: name });
    }
  }
  return edits;
}

/**
 * The text of `path` with `edits` made, right to left on each line so the columns hold.
 * @param {string} path
 * @param {readonly Edit[]} edits
 * @returns {string}
 */
function _rewritten(path, edits) {
  const lines = readText(path).split("\n");
  for (const edit of [...edits].sort((left, right) => right.line - left.line || right.start - left.start)) {
    const text = lines[edit.line - 1];
    lines[edit.line - 1] = text.slice(0, edit.start) + edit.text + text.slice(edit.end);
  }
  return lines.join("\n");
}

/**
 * The specification and delta files `target` names, its subject and its number; refuses what cannot be.
 * @param {Run} run
 * @param {SpecTexts} texts
 * @param {string} target
 * @param {string} name
 * @returns {{family: Spec[], subject: string, number: number}}
 * @throws {SpecError} the target or the name is unusable, or another requirement holds the name
 */
function _renameFamily(run, texts, target, name) {
  const errors = texts.errors;
  const match = RENAME_TARGET.exec(target);
  if (match === null) {
    throw new SpecError(fill(errors.rename_target, { target }));
  }
  if (!NAME_FORM.test(name)) {
    throw new SpecError(fill(errors.rename_form, { target, name }));
  }
  const subject = posix
    .basename(match[1])
    .replace(/\.md$/u, "")
    .replace(/\.spec$/u, "");
  const number = pyInt(match[2]);
  const values = { target, subject, number: String(number), name };
  const family = run.specs.filter((spec) => _subject(spec) === subject);
  if (family.length === 0) {
    throw new SpecError(fill(errors.rename_spec, values));
  }
  const held = family.flatMap((spec) => spec.requirements);
  if (!held.some((item) => item.number === number)) {
    throw new SpecError(fill(errors.rename_number, values));
  }
  const taken = held.find((item) => item.number !== number && item.name === name);
  if (taken !== undefined) {
    throw new SpecError(fill(errors.rename_taken, { ...values, other: String(taken.number) }));
  }
  const ordered = family.sort(
    (left, right) =>
      Number(Boolean(left.delta)) - Number(Boolean(right.delta)) || codePointCompare(left.path, right.path),
  );
  return { family: ordered, subject, number };
}

/**
 * The rename of `target` (`<specification>#R<n>`) to `name`, written nowhere yet (§4.3 rule 4).
 *
 * It rewrites the heading in the specification and its delta files, every citation outside code and archives,
 * and every step that carries an old name.
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @param {string} target
 * @param {string} name
 * @returns {Rename}
 * @throws {RecordError} the project's record does not parse
 * @throws {SpecError} the target or the name is unusable, or another requirement holds the name
 */
export function planRename(projectRoot, texts, target, name) {
  const run = _openRun(projectRoot, texts, new Report(texts, projectRoot), readPlans);
  const { family, subject, number } = _renameFamily(run, texts, target, name);
  const old = new Set(
    family.flatMap((spec) =>
      spec.requirements.filter((item) => item.number === number && _named(item)).map((item) => item.name),
    ),
  );
  const edits = [
    ..._headingEdits(run, family, number, name),
    ..._citationEdits(run, subject, number, old, name),
    ..._stepEdits(run, family, number, old, name),
  ];
  /** @type {Map<string, Edit[]>} */
  const byPath = new Map();
  for (const edit of edits) {
    byPath.set(edit.path, [...(byPath.get(edit.path) ?? []), edit]);
  }
  /** @type {string[]} */
  const lines = [];
  for (const [path, own] of byPath) {
    const text = readText(path).split("\n");
    for (const edit of own) {
      const before = text[edit.line - 1].slice(edit.start, edit.end);
      const values = { path: displayPath(path, projectRoot), line: String(edit.line), before };
      lines.push(fill(texts.rename.line, { ...values, after: edit.text }));
    }
  }
  const writes = [...byPath].map(([path, own]) => /** @type {[string, string]} */ ([path, _rewritten(path, own)]));
  return { lines, writes, old: [...old].sort(codePointCompare).join(", ") };
}

/**
 * The first line `rename` prints: the target, its old name and its new one, preview or written.
 * @param {Rename} rename
 * @param {SpecTexts} texts
 * @param {string} target
 * @param {string} name
 * @param {{applied: boolean}} options
 * @returns {string}
 */
export function renameHeader(rename, texts, target, name, { applied }) {
  const shown = rename.old || texts.rename.unnamed;
  return fill(texts.rename[applied ? "applied" : "preview"], { target, old: shown, name });
}

/**
 * Write a planned rename through `park`'s writer, so a failure leaves every file as it was.
 * @param {Rename} rename
 */
export function applyRename(rename) {
  writeFiles(rename.writes);
}

// --------------------------------------------------------------------------------------
// git: the base of the drift check and the pack of an athlos
// --------------------------------------------------------------------------------------

const GIT_MILLISECONDS = 60_000;
const BRANCH_ATHLOS = /^_aitna\/((?:[A-Z]\p{Nd}+|_T\p{Nd}+))-.+\.(\p{Nd}+)$/su;
const REMOTE = "origin";
const REMOTE_MILLISECONDS = 10_000;
const REMOTE_HEAD = /^ref: refs\/heads\/(\S+)\s+HEAD$/mu;
const LOCAL_TARGETS = ["develop", "main", "master"];
const QUOTE_OF_SPEC = new RegExp(String.raw`^([${WORD}./-]+\.spec)(?:\.md)? R(\p{Nd}+): (.+)$`, "su");
const PYTHON_DEFINITION = /^(\s*)(?:async\s+def|def|class)\s+([\p{L}_][\p{L}\p{N}_]*)/u;

/**
 * One git command in `root`; its exit status is the caller's to read.
 * @param {string} root
 * @param {SpecTexts} texts
 * @param {string[]} args
 * @returns {{status: number, stdout: string, stderr: string}}
 * @throws {SpecError} git is absent or does not answer in time
 */
function _gitRun(root, texts, args) {
  const done = spawnSync("git", args, {
    cwd: root,
    encoding: "utf8",
    timeout: GIT_MILLISECONDS,
    maxBuffer: 1 << 28,
  });
  if (done.error !== undefined || done.status === null) {
    const why = done.error === undefined ? "no exit status" : done.error.message;
    throw new SpecError(fill(texts.errors.git, { args: args.join(" "), why }));
  }
  return { status: done.status, stdout: done.stdout.replace(/\r\n?/gu, "\n"), stderr: done.stderr };
}

/**
 * The output of one git command in `root`.
 * @param {string} root
 * @param {SpecTexts} texts
 * @param {...string} args
 * @returns {string}
 * @throws {SpecError} git fails, its own first line of complaint named
 */
function _git(root, texts, ...args) {
  const done = _gitRun(root, texts, args);
  if (done.status !== 0) {
    const lines = done.stderr.trim().split("\n");
    const why = lines[0] || `exit status ${done.status}`;
    throw new SpecError(fill(texts.errors.git, { args: args.join(" "), why }));
  }
  return done.stdout;
}

/**
 * The text of `path` (from `root`) at `revision`, or `null` when the revision holds no such file.
 * @param {string} root
 * @param {SpecTexts} texts
 * @param {string} revision
 * @param {string} path
 * @returns {string | null}
 */
function _textAt(root, texts, revision, path) {
  const done = _gitRun(root, texts, ["show", `${revision}:./${path}`]);
  return done.status === 0 ? done.stdout : null;
}

/**
 * The branch the remote's HEAD names, or `null` when the remote does not answer or names none.
 *
 * It asks `origin` with no prompt and a short timeout; a missing remote, no network and a slow answer are the
 * expected ways it does not answer, so none of them throws.
 * @param {string} root
 * @returns {string | null}
 */
function _remoteHead(root) {
  const done = spawnSync("git", ["ls-remote", "--symref", REMOTE, "HEAD"], {
    cwd: root,
    encoding: "utf8",
    stdio: ["ignore", "pipe", "pipe"],
    timeout: REMOTE_MILLISECONDS,
    env: { ...process.env, GIT_TERMINAL_PROMPT: "0" },
  });
  if (done.error !== undefined || done.status !== 0) {
    return null;
  }
  return REMOTE_HEAD.exec(done.stdout.replace(/\r\n?/gu, "\n"))?.[1] ?? null;
}

/**
 * The ref of the branch `name` here, local or remote-tracking; `null` when neither is a commit.
 * @param {string} root
 * @param {SpecTexts} texts
 * @param {string} name
 * @returns {string | null}
 */
function _resolved(root, texts, name) {
  for (const ref of [name, `${REMOTE}/${name}`]) {
    if (_gitRun(root, texts, ["rev-parse", "--verify", "--quiet", `${ref}^{commit}`]).status === 0) {
      return ref;
    }
  }
  return null;
}

/**
 * Where a default branch is looked up with no remote answer: the local `origin/HEAD`, then the usual names.
 * @param {string} root
 * @param {SpecTexts} texts
 * @returns {string[]}
 */
function _localCandidates(root, texts) {
  const done = _gitRun(root, texts, ["symbolic-ref", "--quiet", "--short", `refs/remotes/${REMOTE}/HEAD`]);
  const prefix = `${REMOTE}/`;
  const text = done.status === 0 ? done.stdout.trim() : "";
  const named = text.startsWith(prefix) ? text.slice(prefix.length) : text;
  return [named, ...LOCAL_TARGETS].filter(Boolean);
}

/**
 * The target branch (D-A89-4-TARGET): the one named, else the remote's default branch.
 *
 * `target` is the `--target` option or the record's `[git] default_branch`, the entry point's choice. With
 * neither, `git ls-remote --symref origin HEAD` names the branch; when the remote does not answer, the first of
 * the local `origin/HEAD`, `develop`, `main` and `master` that exists is taken.
 * @param {string} root
 * @param {SpecTexts} texts
 * @param {string | null} target
 * @returns {string}
 * @throws {SpecError} no such branch is a commit of this repository
 */
function _targetRef(root, texts, target) {
  let names;
  if (target) {
    names = [target];
  } else {
    const remote = _remoteHead(root);
    names = remote ? [remote] : _localCandidates(root, texts);
  }
  for (const name of names) {
    const ref = _resolved(root, texts, name);
    if (ref !== null) {
      return ref;
    }
  }
  throw new SpecError(fill(texts.errors.no_target, { names: names.join(", ") }));
}

/**
 * @param {string} root
 * @param {SpecTexts} texts
 * @param {string} revision
 * @returns {string}
 */
function _short(root, texts, revision) {
  return _git(root, texts, "rev-parse", "--short", revision).trim();
}

/**
 * What a drift check compares against: the git revision and the athlos the checked-out branch belongs to
 * (`""` when the branch name is no job branch's, `_aitna/<ergon>-<name>.<n>`).
 * @typedef {{readonly ref: string, readonly athlos: string}} Base
 */

/**
 * The base of `spec check --base`: `ref`, or the merge base with the target branch when `ref` is empty.
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @param {string} ref
 * @param {string | null} [target]
 * @returns {Base}
 * @throws {SpecError} git cannot read the repository, `ref` is no commit, or no target branch exists
 */
export function readBase(projectRoot, texts, ref, target = null) {
  let resolved = ref;
  if (ref) {
    _git(projectRoot, texts, "rev-parse", "--verify", "--quiet", `${ref}^{commit}`);
  } else {
    resolved = _git(projectRoot, texts, "merge-base", "HEAD", _targetRef(projectRoot, texts, target)).trim();
  }
  const branch = _git(projectRoot, texts, "rev-parse", "--abbrev-ref", "HEAD").trim();
  const found = BRANCH_ATHLOS.exec(branch);
  return { ref: resolved, athlos: found ? `${found[1]}.${found[2]}` : "" };
}

/**
 * The indentation of a line, as the length of its leading whitespace.
 * @param {string} line
 * @returns {number}
 */
function _indent(line) {
  return line.length - line.trimStart().length;
}

/**
 * The index just past the close of the string `quote` (one or three quote characters) searched from `index`, or -1
 * when the line ends inside it.
 * @param {string} line
 * @param {number} index
 * @param {string} quote
 * @returns {number}
 */
function _stringClose(line, index, quote) {
  let at = index;
  while (at < line.length) {
    if (line[at] === "\\") {
      at += 2;
    } else if (line.startsWith(quote, at)) {
      return at + quote.length;
    } else {
      at++;
    }
  }
  return -1;
}

/**
 * The index past a string literal opening at `index`, or -1 when the line ends inside it; a triple-quoted string
 * left open is kept in `state.triple`.
 * @param {string} line
 * @param {number} index
 * @param {{depth: number, triple: string | null}} state
 * @returns {number}
 */
function _pastString(line, index, state) {
  const triple = line[index].repeat(3);
  const quote = line.startsWith(triple, index) ? triple : line[index];
  const close = _stringClose(line, index + quote.length, quote);
  if (close < 0 && quote === triple) {
    state.triple = triple;
  }
  return close;
}

/**
 * How a character moves the bracket depth: +1 for an opening bracket, -1 for a closing one, 0 otherwise.
 * @param {string} char
 * @returns {number}
 */
function _bracketStep(char) {
  if ("([{".includes(char)) {
    return 1;
  }
  return ")]}".includes(char) ? -1 : 0;
}

/**
 * Reads one line of Python source into `state` (open brackets, an open triple-quoted string) and answers whether it
 * ends in a backslash continuation.
 * @param {string} line
 * @param {{depth: number, triple: string | null}} state
 * @returns {boolean}
 */
function _scanLine(line, state) {
  let index = 0;
  if (state.triple !== null) {
    index = _stringClose(line, 0, state.triple);
    if (index < 0) {
      return false;
    }
    state.triple = null;
  }
  while (index >= 0 && index < line.length) {
    const char = line[index];
    if (char === "#") {
      return false;
    }
    if (char === "'" || char === '"') {
      index = _pastString(line, index, state);
      continue;
    }
    state.depth = Math.max(0, state.depth + _bracketStep(char));
    index++;
  }
  return index >= 0 && line.endsWith("\\");
}

/**
 * For each line of a Python source, whether it starts inside what an earlier line opened — a bracket, a
 * triple-quoted string or a backslash continuation — so that its indentation ends no block, as Python's tokenizer
 * reads it.
 * @param {readonly string[]} lines
 * @returns {boolean[]}
 */
function _continuedLines(lines) {
  /** @type {boolean[]} */
  const continued = [];
  const state = { depth: 0, triple: /** @type {string | null} */ (null) };
  let backslash = false;
  for (const line of lines) {
    continued.push(state.depth > 0 || state.triple !== null || backslash);
    backslash = _scanLine(line, state);
  }
  return continued;
}

/**
 * The line range `[start, end)` of the first definition of `name` within `lines[within[0], within[1])`: it starts at a
 * `def`, `async def` or `class` of that name, at the indentation `indent` when one is given, and runs to the next
 * code line indented no deeper than its own that no earlier line continues (`continued`).
 * @param {readonly string[]} lines
 * @param {readonly boolean[]} continued
 * @param {string} name
 * @param {[number, number]} within
 * @param {number | null} indent
 * @returns {[number, number] | null}
 */
function _definitionRange(lines, continued, name, within, indent) {
  for (let index = within[0]; index < within[1]; index++) {
    const found = continued[index] ? null : PYTHON_DEFINITION.exec(lines[index]);
    if (found === null || found[2] !== name || (indent !== null && found[1].length !== indent)) {
      continue;
    }
    return [index, _blockEnd(lines, continued, index, within[1])];
  }
  return null;
}

/**
 * The end of the block a definition at `start` opens: the next code line before `limit` indented no deeper than the
 * definition that no earlier line continues.
 * @param {readonly string[]} lines
 * @param {readonly boolean[]} continued
 * @param {number} start
 * @param {number} limit
 * @returns {number}
 */
function _blockEnd(lines, continued, start, limit) {
  const scope = _indent(lines[start]);
  let end = start + 1;
  while (end < limit && (continued[end] || lines[end].trim() === "" || _indent(lines[end]) > scope)) {
    end++;
  }
  return end;
}

/**
 * The first line of the logical line that holds `index`: the line itself unless an earlier line continues into it.
 * @param {readonly boolean[]} continued
 * @param {number} index
 * @returns {number}
 */
function _logicalStart(continued, index) {
  let start = index;
  while (start > 0 && continued[start]) {
    start--;
  }
  return start;
}

/**
 * The source of the function or class at the `::` chain `names` of a Python file, decorators included, trailing
 * blank and comment lines left out; `null` when the file has none. The twin of `ast` in Python: it reads brackets,
 * strings and indentation, so it does not notice a syntax error that Python compares the whole file for (DV49).
 * @param {string} text
 * @param {readonly string[]} names
 * @returns {string | null}
 */
function _pythonSource(text, names) {
  const lines = text.split("\n");
  const continued = _continuedLines(lines);
  /** @type {[number, number] | null} */
  let range = [0, lines.length];
  names.forEach((name, depth) => {
    range = range === null ? null : _definitionRange(lines, continued, name, range, depth === 0 ? 0 : null);
  });
  range ??= _definitionRange(lines, continued, names[names.length - 1], [0, lines.length], null);
  if (range === null) {
    return null;
  }
  const start = _decoratedStart(lines, continued, range[0]);
  let end = range[1];
  while (end > start + 1 && !continued[end - 1] && /^\s*(?:#.*)?$/u.test(lines[end - 1])) {
    end--;
  }
  return lines.slice(start, end).join("\n");
}

/**
 * The first line of a definition at `start` with its decorators: each logical line above it that starts with `@` at
 * the definition's indentation, a decorator over several lines included.
 * @param {readonly string[]} lines
 * @param {readonly boolean[]} continued
 * @param {number} start
 * @returns {number}
 */
function _decoratedStart(lines, continued, start) {
  let first = start;
  while (first > 0) {
    const above = _logicalStart(continued, first - 1);
    if (!lines[above].trim().startsWith("@") || _indent(lines[above]) !== _indent(lines[start])) {
      break;
    }
    first = above;
  }
  return first;
}

/**
 * What a test is compared by (R12): a Python function's source, any other test by its file; `null` means the
 * test is absent (no such file, or no such function in it).
 * @param {string | null} text
 * @param {string} chain
 * @param {string} suffix
 * @returns {string | null}
 */
function _unitText(text, chain, suffix) {
  if (text === null) {
    return null;
  }
  return suffix !== ".py" || !chain ? text : _pythonSource(text, chain.split("::"));
}

/**
 * `requirement number -> its block` of a specification text, blank edges trimmed.
 * @param {string} text
 * @returns {Map<number, string>}
 */
function _requirementBlocks(text) {
  return new Map(
    _segments(text)
      .filter((segment) => segment.number > 0)
      .map((segment) => [segment.number, segment.lines.join("\n").trim()]),
  );
}

/**
 * `family#number` of every requirement the athlos marks `MODIFIED` or `REMOVED` right now.
 * @param {Run} run
 * @param {string} athlos
 * @returns {Set<string>}
 */
function _marks(run, athlos) {
  /** @type {Set<string>} */
  const marks = new Set();
  for (const spec of run.specs) {
    for (const requirement of spec.requirements) {
      const marked = /^(?:MODIFIED|REMOVED)/u.test(requirement.marker);
      if (athlos && marked && _taggedWith(spec, requirement, athlos)) {
        marks.add(`${spec.family}#${requirement.number}`);
      }
    }
  }
  return marks;
}

/**
 * The numbers of `spec`'s requirements the athlos changed or removed and landed since the base: landing drops a
 * marker, so a block that differs from the base's while tagged with the athlos, or that left the file, was changed
 * under a marker that landing resolved.
 * @param {Run} run
 * @param {Base} base
 * @param {Spec} spec
 * @param {string} before
 * @returns {Set<number>}
 */
function _landedMarks(run, base, spec, before) {
  const held = _requirementBlocks(readText(pyPath(run.root, spec.path)));
  /** @type {Set<number>} */
  const changed = new Set();
  for (const [number, block] of _requirementBlocks(before)) {
    const current = spec.requirements.find((item) => item.number === number);
    const rewritten = held.has(number) && held.get(number) !== block;
    if (!held.has(number) || (rewritten && base.athlos && current && _taggedWith(spec, current, base.athlos))) {
      changed.add(number);
    }
  }
  return changed;
}

/**
 * `changed` or `deleted` when the test at `key` differs from the base's, `""` when it does not or is new.
 * @param {Run} run
 * @param {Base} base
 * @param {[string, string]} key
 * @returns {string}
 */
function _testChange(run, base, key) {
  const suffix = _suffix(posix.basename(key[0]));
  const was = _unitText(_textAt(run.root, run.report.texts, base.ref, key[0]), key[1], suffix);
  if (was === null) {
    return "";
  }
  const path = pyPath(run.root, key[0]);
  const now = _unitText(isFile(path) ? readText(path) : null, key[1], suffix);
  if (was === now) {
    return "";
  }
  return now === null ? "deleted" : "changed";
}

/**
 * The requirement of `scenario` in the specification as the base had it, when it was landed there.
 * @param {Spec} old
 * @param {Scenario} scenario
 * @returns {Requirement | null}
 */
function _landedRequirement(old, scenario) {
  const requirement = old.requirements.find((item) => item.number === scenario.requirement);
  return requirement === undefined || requirement.malformed || requirement.marker ? null : requirement;
}

/**
 * A test that a landed requirement's scenario names changed or deleted since the base, with no marker (R12).
 * @param {Run} run
 * @param {Base} base
 */
function _checkDrift(run, base) {
  const marks = _marks(run, base.athlos);
  const texts = run.report.texts;
  /** @type {Set<string>} */
  const reported = new Set();
  for (const spec of run.specs) {
    const before = _isDelta(spec) ? null : _textAt(run.root, texts, base.ref, spec.path);
    if (before === null) {
      continue;
    }
    const old = parseSpec(spec.path, before);
    const excused = new Set(marks);
    for (const number of _landedMarks(run, base, spec, before)) {
      excused.add(`${spec.family}#${number}`);
    }
    for (const scenario of old.scenarios) {
      const requirement = _landedRequirement(old, scenario);
      if (requirement === null || excused.has(`${spec.family}#${requirement.number}`)) {
        continue;
      }
      for (const reference of scenario.references) {
        _driftOf(run, base, { spec, requirement, reference }, reported);
      }
    }
  }
}

/**
 * Report the drift of one reference of a landed requirement, once per requirement and test.
 * @param {Run} run
 * @param {Base} base
 * @param {{spec: Spec, requirement: Requirement, reference: Reference}} found
 * @param {Set<string>} reported
 */
function _driftOf(run, base, { spec, requirement, reference }, reported) {
  const key = _scenarioKey(reference, run.root, run.config.testRoot);
  if (key === null) {
    return;
  }
  const seen = `${spec.path}#${requirement.number}#${key[0]}::${key[1]}`;
  const change = reported.has(seen) ? "" : _testChange(run, base, key);
  if (!change) {
    return;
  }
  reported.add(seen);
  const current = spec.requirements.find((item) => item.number === requirement.number);
  run.report.add("drift", spec.path, current ? current.line : 0, {
    number: requirement.number,
    test: key[1] ? `${key[0]}::${key[1]}` : key[0],
    change,
    ref: base.ref,
    athlos: base.athlos || run.report.texts.drift_no_athlos,
    where: _where(spec),
  });
}

/**
 * What `spec pack` reads out for the review: the lines it prints and the findings that fail the carry.
 * @typedef {{readonly athlos: string, readonly lines: readonly string[], readonly findings: readonly Finding[]}} Pack
 */

/**
 * The revisions a pack reads: the target, the merge base, the head, the last landing commit (`""` for none) and
 * the parent of the landing commit (the head when there is none).
 * @typedef {{readonly target: string, readonly base: string, readonly head: string, readonly landing: string, readonly reviewed: string}} Revisions
 */

/**
 * @param {Run} run
 * @param {string} athlos
 * @param {string | null} target
 * @returns {Revisions}
 */
function _revisions(run, athlos, target) {
  const root = run.root;
  const texts = run.report.texts;
  const targetRef = _targetRef(root, texts, target);
  const base = _git(root, texts, "merge-base", "HEAD", targetRef).trim();
  const log = _git(root, texts, "log", "--no-merges", "--format=%H%x09%s", `${targetRef}..HEAD`);
  const pattern = new RegExp(String.raw`^${_escape(athlos)}: land(?![${WORD}])`, "u");
  const line = log.split("\n").find((item) => pattern.test(item.slice(item.indexOf("\t") + 1)));
  const landing = line === undefined ? "" : line.slice(0, line.indexOf("\t"));
  const reviewed = landing ? _git(root, texts, "rev-parse", `${landing}^`).trim() : "HEAD";
  return { target: targetRef, base, head: "HEAD", landing, reviewed };
}

/**
 * The other athloses a requirement waits for: those its scenarios belong to that are not finished (R6.11).
 * @param {Spec} spec
 * @param {Requirement} requirement
 * @param {string} athlos
 * @param {(athlos: string) => boolean} finished
 * @returns {string[]}
 */
function _waitingAthloses(spec, requirement, athlos, finished) {
  const others = new Set(
    spec.scenarios
      .filter((scenario) => scenario.requirement === requirement.number)
      .flatMap((scenario) => scenarioAthloses(spec, scenario)),
  );
  others.delete(athlos);
  return [...others].sort(_compareAthloses).filter((other) => !finished(other));
}

/**
 * The athlos still holds a marker of its own, or its delta file (R10.1).
 * @param {Run} run
 * @param {string} athlos
 * @param {(athlos: string) => boolean} finished
 */
function _checkUnlanded(run, athlos, finished) {
  for (const spec of run.specs) {
    if (_isDelta(spec)) {
      if (spec.delta === athlos) {
        run.report.add("pack-delta-left", spec.path, 0, { athlos });
      }
      continue;
    }
    for (const requirement of spec.requirements) {
      const own = requirement.marker && _taggedWith(spec, requirement, athlos);
      if (own && _waitingAthloses(spec, requirement, athlos, finished).length === 0) {
        run.report.add("pack-unlanded", spec.path, requirement.line, {
          number: requirement.number,
          marker: requirement.marker,
          athlos,
          spec: spec.path,
        });
      }
    }
  }
}

/**
 * @param {Run} run
 * @param {string} path
 * @returns {boolean}
 */
function _isContractPath(run, path) {
  return path.endsWith(SPEC_SUFFIX) || run.specs.some((spec) => spec.path === path);
}

/**
 * The files the athlos's scenarios name as their tests, in `specs`.
 * @param {Run} run
 * @param {string} athlos
 * @param {readonly Spec[]} specs
 * @returns {Set<string>}
 */
function _namedTests(run, athlos, specs) {
  /** @type {Set<string>} */
  const named = new Set();
  for (const spec of specs) {
    for (const scenario of spec.scenarios) {
      if (!scenarioAthloses(spec, scenario).includes(athlos)) {
        continue;
      }
      for (const reference of scenario.references) {
        const key = _scenarioKey(reference, run.root, run.config.testRoot);
        if (key !== null) {
          named.add(key[0]);
        }
      }
    }
  }
  return named;
}

/**
 * A commit after the last landing commit that touches the contract is fixed forward, never accepted (R10.2).
 * A merge of the target branch does not count: its commits are the target's, and a merge commit is no change.
 * @param {Run} run
 * @param {string} athlos
 * @param {Revisions} revisions
 * @param {readonly Spec[]} reviewedSpecs
 */
function _checkAfterLanding(run, athlos, revisions, reviewedSpecs) {
  if (!revisions.landing) {
    return;
  }
  const root = run.root;
  const texts = run.report.texts;
  const contractTests = _namedTests(run, athlos, [...run.specs, ...reviewedSpecs]);
  const listing = _git(root, texts, "rev-list", "--no-merges", `${revisions.landing}..HEAD`, `^${revisions.target}`);
  for (const commit of listing.split(/\s+/u).filter(Boolean)) {
    const names = _git(root, texts, "diff-tree", "-r", "--no-commit-id", "--name-only", "--relative", commit)
      .split("\n")
      .filter(Boolean);
    const touched = names.filter((name) => _isContractPath(run, name) || contractTests.has(name));
    if (touched.length > 0) {
      run.report.add("pack-contract-after", "", 0, {
        commit: _short(root, texts, commit),
        subject: _git(root, texts, "log", "-1", "--format=%s", commit).trim(),
        paths: touched.join(", "),
        landing: _short(root, texts, revisions.landing),
        athlos,
      });
    }
  }
}

/**
 * The specification and delta files that differ between the merge base and the reviewed or the head text.
 * @param {Run} run
 * @param {Revisions} revisions
 * @returns {string[]}
 */
function _changedContract(run, revisions) {
  /** @type {Set<string>} */
  const names = new Set();
  for (const end of new Set([revisions.reviewed, revisions.head])) {
    const listing = _git(
      run.root,
      run.report.texts,
      ...["diff", "--name-only", "--no-renames", "--relative", revisions.base, end],
    );
    for (const name of listing.split("\n")) {
      if (name && _isContractPath(run, name)) {
        names.add(name);
      }
    }
  }
  return [...names].sort(codePointCompare);
}

/**
 * The three texts of each changed specification: at the merge base, as reviewed, at the head (design 6.2).
 * @param {Run} run
 * @param {Revisions} revisions
 * @param {readonly string[]} paths
 * @returns {string[]}
 */
function _carriedLines(run, revisions, paths) {
  const root = run.root;
  const texts = run.report.texts;
  const packTexts = texts.pack;
  const stops = [
    ["merge base", revisions.base, ""],
    ["as reviewed", revisions.reviewed, packTexts.reviewed_of],
    ["head", revisions.head, ""],
  ];
  /** @type {string[]} */
  const lines = [];
  for (const path of paths) {
    for (const [label, revision, note] of stops) {
      if (label === "as reviewed" && !revisions.landing) {
        continue;
      }
      lines.push(fill(packTexts.section, { path, label, note }));
      const text = _textAt(root, texts, revision, path);
      lines.push(...(text === null ? [packTexts.absent] : text.replace(/\n+$/u, "").split("\n")));
    }
  }
  return lines;
}

/**
 * @param {Run} run
 * @param {string} athlos
 * @param {Revisions} revisions
 */
function _checkTargetMoved(run, athlos, revisions) {
  const root = run.root;
  const texts = run.report.texts;
  const done = _gitRun(root, texts, ["merge-base", "--is-ancestor", revisions.target, "HEAD"]);
  if (done.status !== 0 && done.status !== 1) {
    throw new SpecError(fill(texts.errors.git, { args: "merge-base --is-ancestor", why: done.stderr.trim() }));
  }
  if (done.status === 1) {
    run.report.add("pack-target-stale", "", 0, {
      target: revisions.target,
      athlos,
    });
  }
}

/**
 * @param {string} text
 * @returns {string}
 */
function _squashed(text) {
  return text.trim().split(/\s+/u).join(" ");
}

/**
 * `[owner path, number, quote]` a `MODIFIED` or `REMOVED` marker names; the owner is `""` for its own.
 * @param {Requirement} requirement
 * @param {ReadonlyMap<string, string>} byName
 * @returns {[string, number, string]}
 */
function _quoted(requirement, byName) {
  const open = requirement.marker.indexOf("(");
  const statement = open >= 0 ? requirement.marker.slice(open + 1, -1) : "";
  const found = QUOTE_OF_SPEC.exec(statement);
  if (found === null) {
    return ["", requirement.number, statement];
  }
  const name = `${posix.basename(found[1])}.md`;
  return [byName.get(name) ?? name, pyInt(found[2]), found[3]];
}

/**
 * A quote the target moved, an `ADDED` number the target holds (R11.3), read from the text as reviewed.
 * @param {Run} run
 * @param {Revisions} revisions
 * @param {readonly string[]} paths
 */
function _checkAgainstTarget(run, revisions, paths) {
  const root = run.root;
  const texts = run.report.texts;
  const byName = new Map(run.specs.map((spec) => [posix.basename(spec.path), spec.path]));
  for (const path of paths) {
    const reviewed = _textAt(root, texts, revisions.reviewed, path);
    if (reviewed === null) {
      continue;
    }
    const spec = parseSpec(path, reviewed);
    const own = spec.delta ? posix.join(posix.dirname(path), spec.subject) : path;
    const held = _requirementBlocks(_textAt(root, texts, revisions.target, own) ?? "");
    const before = _requirementBlocks(_textAt(root, texts, revisions.base, path) ?? "");
    const written = _requirementBlocks(reviewed);
    for (const requirement of spec.requirements) {
      // the branch did not write it when the merge base holds it as it stands
      if (before.get(requirement.number) !== written.get(requirement.number)) {
        _checkWritten(
          run,
          requirement,
          { path, own, held, before, others: spec.requirements },
          { target: revisions.target, byName },
        );
      }
    }
  }
}

/**
 * One requirement the branch wrote: an `ADDED` number the target holds, or a `MODIFIED` or `REMOVED` quote it moved.
 * @param {Run} run
 * @param {Requirement} requirement
 * @param {{path: string, own: string, held: ReadonlyMap<number, string>, before: ReadonlyMap<number, string>, others: readonly Requirement[]}} where
 * @param {{target: string, byName: ReadonlyMap<string, string>}} against
 */
function _checkWritten(run, requirement, where, against) {
  const kind = requirement.marker.split(" ", 1)[0];
  // a number the merge base and the target hold alike is the branch's to edit (naming it, R15.7): only one the
  // target holds otherwise is a clash
  const clash =
    where.held.has(requirement.number) && where.held.get(requirement.number) !== where.before.get(requirement.number);
  if (kind === "ADDED" && clash) {
    const free = Math.max(...where.held.keys(), ...where.others.map((item) => item.number)) + 1;
    run.report.add("pack-number-held", where.path, requirement.line, {
      number: requirement.number,
      spec: where.path,
      target: against.target,
      owner: where.own,
      next: free,
    });
  } else if (kind === "MODIFIED" || kind === "REMOVED") {
    _checkQuote(run, requirement, where, against);
  }
}

/**
 * @param {Run} run
 * @param {Requirement} requirement
 * @param {{path: string, own: string, held: ReadonlyMap<number, string>}} where
 * @param {{target: string, byName: ReadonlyMap<string, string>}} against
 */
function _checkQuote(run, requirement, { path, own, held }, { target, byName }) {
  const [owner, number, quote] = _quoted(requirement, byName);
  const blocks =
    !owner || owner === own ? held : _requirementBlocks(_textAt(run.root, run.report.texts, target, owner) ?? "");
  const block = blocks.get(number);
  if (block !== undefined && _squashed(block).includes(_squashed(quote))) {
    return;
  }
  run.report.add("pack-quote-moved", path, requirement.line, {
    number,
    spec: path,
    quote,
    target,
    held: block === undefined ? `no R${number}` : `R${number} with a different text`,
  });
}

/**
 * What the review of a job branch reads before a carry or a pull request (D-A89-PACK (a), design 6.2).
 *
 * Fails the branch whose athlos still holds a marker or a delta file, whose target branch is not merged in, that has
 * a commit touching the contract after its last landing commit, or whose quotes and added numbers the target has
 * moved; carries each changed specification at the merge base, as reviewed (the parent of the landing commit, delta
 * included) and at the head. It reads git and writes nothing.
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @param {string} athlos
 * @param {string | null} [target]
 * @param {{plans?: (projectRoot: string, report: Report) => Plans | null}} [options] `plans` replaces the plan reader (a test's)
 * @returns {Pack}
 * @throws {RecordError} the project's record does not parse
 * @throws {SpecError} the record's values are unusable, git cannot read the repository, or no target branch exists
 */
export function pack(projectRoot, texts, athlos, target = null, options = {}) {
  const report = new Report(texts, projectRoot);
  const run = _openRun(projectRoot, texts, report, options.plans ?? readPlans);
  /** @type {Map<string, boolean>} */
  const finishedCache = new Map();
  const finished = (/** @type {string} */ other) => {
    if (!finishedCache.has(other)) {
      finishedCache.set(other, _isFinished(projectRoot, texts, other, options));
    }
    return finishedCache.get(other) === true;
  };
  const revisions = _revisions(run, athlos, target);
  const paths = _changedContract(run, revisions);
  const reviewedSpecs = paths.flatMap((path) => {
    const text = _textAt(projectRoot, texts, revisions.reviewed, path);
    return text === null ? [] : [parseSpec(path, text)];
  });
  _checkUnlanded(run, athlos, finished);
  _checkTargetMoved(run, athlos, revisions);
  _checkAfterLanding(run, athlos, revisions, reviewedSpecs);
  _checkAgainstTarget(run, revisions, paths);
  const landing = revisions.landing
    ? _git(projectRoot, texts, "log", "-1", "--format=%s", revisions.landing).trim()
    : "";
  const header = fill(texts.pack.header, {
    athlos,
    target: revisions.target,
    landing: landing ? `"${landing}"` : texts.pack.none,
  });
  report.add("pack-summary", "", 0, { athlos, count: paths.length, target: revisions.target });
  return { athlos, lines: [header, ..._carriedLines(run, revisions, paths)], findings: report.findings };
}

// --------------------------------------------------------------------------------------
// the entry
// --------------------------------------------------------------------------------------

/**
 * Read the record, the specifications, the measurements and, when there are specifications, the plans.
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @param {Report} report
 * @param {(projectRoot: string, report: Report) => Plans | null} plans
 * @returns {Run}
 * @throws {RecordError} the project's record does not parse
 * @throws {SpecError} the record's `[spec]` or `[test]` values are unusable
 */
function _openRun(projectRoot, texts, report, plans) {
  const config = readConfig(projectRoot, texts);
  const specs = specFiles(projectRoot, config, texts).map((path) =>
    parseSpec(report.display(path), fs.readFileSync(path).toString("utf8").replace(/\r\n?/gu, "\n")),
  );
  const measurementsPath = pyPath(aitnaRoot(projectRoot), texts.measurements_file);
  const measurements = isFile(measurementsPath) ? readText(measurementsPath) : "";
  return {
    root: projectRoot,
    config,
    specs,
    plans: specs.length > 0 ? plans(projectRoot, report) : null,
    measurements,
    measurementsFile: report.display(measurementsPath),
    report,
  };
}

/**
 * Every finding of the specification check of `projectRoot`, in rule order, ending with a summary.
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @param {{plans?: (projectRoot: string, report: Report) => Plans | null, base?: Base | null}} [options] `plans`
 *   replaces the plan reader (a test's); a `base` (`spec check --base`) adds the drift of landed tests (R12)
 * @returns {Finding[]}
 * @throws {RecordError} the project's record does not parse
 * @throws {SpecError} the record's `[spec]` or `[test]` values are unusable, or git cannot read the base
 */
export function check(projectRoot, texts, { plans = readPlans, base = null } = {}) {
  const report = new Report(texts, projectRoot);
  const run = _openRun(projectRoot, texts, report, plans);
  const specs = run.specs;
  if (specs.length === 0) {
    report.add("no-specs", "", 0, { paths: run.config.paths.join(", ") });
    return report.findings;
  }
  const checked = _checkPlans(run);
  _checkNames(run);
  _checkRequirementNames(run);
  for (const spec of specs) {
    _checkStage(run, spec);
    _checkRequirements(run, spec);
    _checkScenarios(run, spec, checked);
    _checkTable(run, spec);
    _checkOpen(run, spec);
    _checkModified(run, spec);
    _checkGroundStage(run, spec);
    if (_isDelta(spec)) {
      _checkDelta(run, spec);
    }
  }
  _checkCitations(run);
  if (base !== null) {
    _checkDrift(run, base);
  }
  report.add("summary", "", 0, {
    specs: specs.length,
    requirements: specs.reduce((total, spec) => total + spec.requirements.length, 0),
    scenarios: specs.reduce((total, spec) => total + spec.scenarios.length, 0),
  });
  return report.findings;
}

// --------------------------------------------------------------------------------------
// the way back from a test
// --------------------------------------------------------------------------------------

const SHOWN_KINDS = ["unit", "twin", "conf"];

/**
 * `posixpath.normpath`: a trailing slash dropped, `.` and `..` folded.
 * @param {string} path
 * @returns {string}
 */
function _normpath(path) {
  const folded = posix.normalize(path);
  return folded.length > 1 && folded.endsWith("/") ? folded.slice(0, -1) : folded;
}

const PARAMETER_ID = /\[.*\]$/u;

/**
 * A test reference's file, normalized from the project root, and its `::` chain (`""` for none).
 *
 * A pytest parameter id (`test_a[case-1]`) is dropped: a scenario names the test, not one case of it.
 * @param {string} target
 * @param {string} projectRoot
 * @param {string} testRoot
 * @returns {[string, string]}
 * @throws {SpecReferenceError} the path breaks the project-root rule
 */
function _testKey(target, projectRoot, testRoot) {
  const split = target.indexOf("::");
  const pathText = split < 0 ? target : target.slice(0, split);
  const rest = split < 0 ? "" : target.slice(split + 2);
  const path = _resolveReference(pathText, projectRoot, testRoot);
  return [_normpath(relativeTo(path, projectRoot) ?? path), rest.replace(PARAMETER_ID, "")];
}

/**
 * Whether a reference's key names the wanted test: the same file and chain, or its name without a class.
 * @param {[string, string] | null} key
 * @param {[string, string]} wanted
 * @returns {boolean}
 */
function _namesTest(key, wanted) {
  if (key === null || key[0] !== wanted[0]) {
    return false;
  }
  const chain = key[1];
  if (chain === wanted[1]) {
    return true;
  }
  const last = wanted[1].slice(wanted[1].lastIndexOf("::") < 0 ? 0 : wanted[1].lastIndexOf("::") + 2);
  return chain !== "" && !chain.includes("::") && last === chain;
}

/**
 * The key of the test a reference names, or `null` for a kind `show` does not follow or a path that breaks the rule.
 * @param {Reference} reference
 * @param {string} projectRoot
 * @param {string} testRoot
 * @returns {[string, string] | null}
 */
function _scenarioKey(reference, projectRoot, testRoot) {
  if (!SHOWN_KINDS.includes(reference.kind) || !reference.target) {
    return null;
  }
  try {
    return _testKey(reference.target, projectRoot, testRoot);
  } catch (exc) {
    if (!(exc instanceof SpecReferenceError)) {
      throw exc;
    }
    return null;
  }
}

/**
 * The path of the design a specification's `Design:` link names, from the project root (`""` for none).
 * @param {Spec} spec
 * @returns {string}
 */
function _designPath(spec) {
  if (!spec.design) {
    return "";
  }
  return _normpath(posix.join(posix.dirname(spec.path), spec.design));
}

/**
 * The lines `show --test` prints for one scenario: its id, its requirement, the ground, athloses, design.
 * @param {Spec} spec
 * @param {Scenario} scenario
 * @param {string} design the design's path from the project root, `""` for none
 * @param {Record<string, string>} texts the `show` texts
 * @returns {string[]}
 */
function _shown(spec, scenario, design, texts) {
  const requirement = spec.requirements.find((item) => item.number === scenario.requirement);
  const none = texts.none;
  /** @type {[string, Record<string, string | number>][]} */
  const lines = [
    ["scenario", { subject: spec.family.replace(/\.spec$/u, ""), id: scenarioId(scenario), title: scenario.title }],
    [
      "requirement",
      {
        token: requirement ? requirementToken(requirement) : `R${scenario.requirement}`,
        title: requirement ? requirement.title : none,
      },
    ],
    ["ground", { ground: (requirement ? requirement.ground : "") || none }],
    ["athloses", { athloses: (requirement ? requirement.athlosText : "") || none }],
    ["design", { design: design || none }],
    ["specification", { path: spec.path, line: scenario.line }],
  ];
  return lines.map(([key, values]) =>
    fill(texts[key], Object.fromEntries(Object.entries(values).map(([name, value]) => [name, String(value)]))),
  );
}

/**
 * The lines of every scenario that names `test` (`<file>::<name>`, or a `conf` file), in file order.
 *
 * An empty list means no scenario names it.
 * @param {string} projectRoot
 * @param {string} test
 * @param {SpecTexts} texts
 * @returns {string[]}
 * @throws {RecordError} the project's record does not parse
 * @throws {SpecError} the record's values are unusable, or `test` breaks the project-root rule
 */
export function showTest(projectRoot, test, texts) {
  const config = readConfig(projectRoot, texts);
  let wanted;
  try {
    wanted = _testKey(test, projectRoot, config.testRoot);
  } catch (exc) {
    if (!(exc instanceof SpecReferenceError)) {
      throw exc;
    }
    throw new SpecError(_testRefError(test, exc, projectRoot, texts));
  }
  const specs = specFiles(projectRoot, config, texts).map((path) =>
    parseSpec(relativeTo(path, projectRoot) ?? path, fs.readFileSync(path).toString("utf8").replace(/\r\n?/gu, "\n")),
  );
  const byPath = new Map(specs.map((spec) => [spec.path, spec]));
  /** @type {string[]} */
  const lines = [];
  for (const spec of specs) {
    const base = spec.delta ? byPath.get(posix.join(posix.dirname(spec.path), spec.subject)) : undefined;
    const design = _designPath(base !== undefined && !spec.design ? base : spec);
    for (const scenario of spec.scenarios) {
      const keys = scenario.references.map((reference) => _scenarioKey(reference, projectRoot, config.testRoot));
      if (keys.some((key) => _namesTest(key, wanted))) {
        lines.push(..._shown(spec, scenario, design, texts.show));
      }
    }
  }
  return lines;
}

/**
 * The one-line error for a `--test` path that breaks the project-root rule, its hint a whole `--test`.
 * @param {string} test
 * @param {SpecReferenceError} exc
 * @param {string} projectRoot
 * @param {SpecTexts} texts
 * @returns {string}
 */
function _testRefError(test, exc, projectRoot, texts) {
  const values = { ...exc.values };
  if (exc.rule === "reference-absolute") {
    const split = test.indexOf("::");
    const chain = split < 0 ? "" : test.slice(split + 2);
    if (values.hint === NO_HINT) {
      return fill(texts.errors.test_outside, { test, root: projectRoot });
    }
    values.hint += chain ? `::${chain}` : "";
  }
  const why = fill(texts.rules[exc.rule].fix, values);
  return fill(texts.errors.test_ref, { test, why });
}

/**
 * The parsed arguments: the command, its athlos or `--test`, and the options.
 * @typedef {{command: string, athlos: string, name: string, test: string | null, root: string | null, strict: boolean, apply: boolean, base: string | null, target: string | null, help: boolean}} Options
 */

const USAGE = `usage: ${PROG} [-h] {check,show,land,pack,rename} ...

Check a project's specifications.

commands:
  check [--strict] [--base [REF]] [--target BRANCH]  Check every specification the record names.
  show ATHLOS       Show where each step of an athlos stands.
  show --test FILE::NAME  Show the scenario a test serves and its intent.
  verify ATHLOS     Run the unit tests of an athlos's scenarios through the project's runner and report each step.
  land ATHLOS [--apply]  Preview, or write, the landing of an athlos's requirements.
  pack ATHLOS [--target BRANCH]  Read what the review of an athlos's job branch needs, and fail what is not ready.
  rename SPEC#R<N> NAME [--apply]  Preview, or write, a requirement's new name at its heading, its citations and its steps.

options:
  -h, --help       show this help message and exit
  --root DIR       Project root (also --project-root). Defaults to the nearest parent holding AGENTS.md beside the dev layer.
  --strict         Warnings fail too (check).
  --test FILE::NAME  The test, written from the project root as in a reference (show, instead of an athlos).
  --base [REF]     Also fail a landed requirement's test changed since REF (default: the merge base with the target) (check).
  --target BRANCH  The target branch (default: [git] default_branch, else the remote's default branch) (check, pack).
`;

/**
 * The options a command line may carry besides its positionals.
 * @typedef {{strict?: boolean, apply?: boolean, test?: string, base?: string, target?: string}} Values
 */

/**
 * The one-line usage error the command and its arguments earn, with the parser that says it, or `null`.
 * @param {readonly string[]} positionals
 * @param {Values} values
 * @returns {{error: string, prog: string} | null}
 */
function _usageError(positionals, values) {
  if (positionals.length === 0) {
    return { error: "the following arguments are required: command", prog: PROG };
  }
  const command = positionals[0];
  if (!["check", "show", "verify", "land", "pack", "rename"].includes(command)) {
    return {
      error: `argument command: invalid choice: ${pyRepr(command)} (choose from 'check', 'show', 'verify', 'land', 'pack', 'rename')`,
      prog: PROG,
    };
  }
  const missing = _subjectError(command, positionals.length - 1, values.test !== undefined);
  if (missing !== "") {
    return { error: missing, prog: `${PROG} ${command}` };
  }
  const stray = _strayArguments(command, positionals, values);
  return stray.length > 0 ? { error: `unrecognized arguments: ${stray.join(" ")}`, prog: PROG } : null;
}

/**
 * What a command lacks or has twice of its subject, the athlos or `--test`, as argparse says it; `""` when fine.
 * @param {string} command
 * @param {number} given how many positionals follow the command
 * @param {boolean} test `--test` is given
 * @returns {string}
 */
function _subjectError(command, given, test) {
  if (command === "show") {
    return _showSubjectError(given, test);
  }
  if (command === "rename" && given < 2) {
    return `the following arguments are required: ${given === 0 ? "requirement, name" : "name"}`;
  }
  return (command === "land" || command === "pack" || command === "verify") && given === 0
    ? "the following arguments are required: athlos"
    : "";
}

/**
 * What `show` lacks or has twice of its subject, as argparse says it; `""` when fine.
 * @param {number} given how many positionals follow the command
 * @param {boolean} test `--test` is given
 * @returns {string}
 */
function _showSubjectError(given, test) {
  if (given > 0 && test) {
    return "argument --test: not allowed with argument athlos";
  }
  return given === 0 && !test ? "one of the arguments athlos --test is required" : "";
}

/**
 * How many positionals the command takes, itself included: `show --test` and `check` take no athlos.
 * @param {string} command
 * @param {Values} values
 * @returns {number}
 */
function _wantedPositionals(command, values) {
  if (command === "rename") {
    return 3;
  }
  if (command === "check" || (command === "show" && values.test !== undefined)) {
    return 1;
  }
  return 2; // show ATHLOS, verify ATHLOS, land ATHLOS, pack ATHLOS
}

/**
 * What the chosen command does not take: extra positionals and the other commands' options.
 * @param {string} command
 * @param {readonly string[]} positionals
 * @param {Values} values
 * @returns {string[]}
 */
function _strayArguments(command, positionals, values) {
  const stray = positionals.slice(_wantedPositionals(command, values));
  /** @type {[string, string | boolean | undefined, boolean][]} the option, its value, whether the command lacks it */
  const options = [
    ["--test", values.test, command !== "show"],
    ["--strict", values.strict, command !== "check"],
    ["--apply", values.apply, command !== "land" && command !== "rename"],
    ["--base", values.base, command !== "check"],
    ["--target", values.target, command !== "check" && command !== "pack"],
  ];
  for (const [flag, value, lacked] of options) {
    if (lacked && value !== undefined && value !== false) {
      stray.push(flag, ...(typeof value === "string" && value ? [value] : []));
    }
  }
  return stray;
}

/**
 * `argv` with a bare `--base` (the last argument, or one followed by an option) written `--base=`, the empty value
 * `argparse`'s `nargs="?"` gives it, which `parseArgs` cannot take as an optional value.
 * @param {readonly string[]} argv
 * @returns {string[]}
 */
function _withBareBase(argv) {
  return argv.map((token, index) => {
    const next = argv[index + 1];
    return token === "--base" && (next === undefined || next.startsWith("-")) ? "--base=" : token;
  });
}

/**
 * The options of a parsed command line, or the one-line usage error and the parser that says it.
 * @param {readonly string[]} positionals
 * @param {Values & {root?: string, "project-root"?: string}} values
 * @returns {Options | {error: string, prog: string}}
 */
function _optionsOf(positionals, values) {
  const refusal = _usageError(positionals, values);
  if (refusal !== null) {
    return refusal;
  }
  return {
    command: positionals[0],
    athlos: positionals[1] ?? "",
    name: positionals[2] ?? "",
    test: values.test ?? null,
    root: values["project-root"] ?? values.root ?? null,
    strict: values.strict === true,
    apply: values.apply === true,
    base: values.base ?? null,
    target: values.target ?? null,
    help: false,
  };
}

/**
 * @param {readonly string[]} argv
 * @returns {Options | {error: string, prog: string}} the options, or the one-line usage error and the parser that says it
 */
function _parse(argv) {
  try {
    const { values, positionals } = parseArgs({
      args: _withBareBase(argv),
      options: {
        root: { type: "string" },
        "project-root": { type: "string" },
        strict: { type: "boolean" },
        apply: { type: "boolean" },
        test: { type: "string" },
        base: { type: "string" },
        target: { type: "string" },
        help: { type: "boolean", short: "h" },
      },
      allowPositionals: true,
      tokens: true,
    });
    if (values.help === true) {
      return {
        command: "",
        athlos: "",
        name: "",
        test: null,
        root: null,
        strict: false,
        apply: false,
        base: null,
        target: null,
        help: true,
      };
    }
    return _optionsOf(positionals, values);
  } catch (exc) {
    const code = /** @type {{code?: string}} */ (exc).code;
    if (typeof code !== "string" || !code.startsWith("ERR_PARSE_ARGS_")) {
      throw exc;
    }
    return { error: /** @type {Error} */ (exc).message.split("\n")[0], prog: PROG };
  }
}

/**
 * The `check` command: the specifications, and with `--base` the change between branches.
 * @param {string} root
 * @param {SpecTexts} texts
 * @param {{base: string | null, target: string | null, strict: boolean}} options
 * @returns {number}
 */
function _runCheck(root, texts, options) {
  const target = options.target || readConfig(root, texts).defaultBranch;
  const base = options.base === null ? null : readBase(root, texts, options.base, target);
  const found = check(root, texts, { base });
  printFindings(found);
  return exitCode(found, { strict: options.strict });
}

/** The verb of each command, as Python's `_COMMANDS` maps it; an unknown command is the parser's, not here. */
const _COMMANDS = /** @type {Record<string, (root: string, texts: SpecTexts, options: Options) => number>} */ ({
  check: _runCheck,
  show: _runShow,
  verify: _runVerify,
  land: _runLand,
  pack: _runPack,
  rename: _runRename,
});

/**
 * CLI entry point: `check` exits by the findings contract, `show <athlos>` prints the steps of an athlos,
 * `show --test` the scenarios that name a test (1 when none does), `verify` the states of an athlos's steps
 * (1 for a checked fail or missing), `land` the landing; a failure to run exits 2.
 * @param {string[]} [argv] the arguments (default: the process's)
 * @returns {number}
 */
export function main(argv = process.argv.slice(2)) {
  const options = _parse(argv);
  if ("error" in options) {
    process.stderr.write(`${options.prog}: error: ${options.error}\n`);
    return 2;
  }
  if (options.help) {
    process.stdout.write(USAGE);
    return 0;
  }
  const texts = specTexts();
  try {
    const { root, notice } = resolveProjectRoot(options.root);
    if (notice) {
      throw new SpecError(fill(texts.errors.root, { notice }));
    }
    return _COMMANDS[options.command](root, texts, options);
  } catch (exc) {
    return _refusal(exc, texts);
  }
}

/**
 * The `show` command: the steps of an athlos, or with `--test` the scenarios that name the test.
 * @param {string} root
 * @param {SpecTexts} texts
 * @param {{athlos: string, test: string | null}} options
 * @returns {number} 1 when no scenario names the test, else 0
 */
function _runShow(root, texts, options) {
  if (options.test === null) {
    const states = show(root, texts, options.athlos);
    const heading = showHeading(root, texts, options.athlos);
    process.stdout.write(`${showLines(states, options.athlos, texts, heading).join("\n")}\n`);
    return 0;
  }
  const lines = showTest(root, options.test, texts);
  if (lines.length === 0) {
    const paths = readConfig(root, texts).paths.join(", ");
    process.stdout.write(`${fill(texts.show.not_found, { test: options.test, paths })}\n`);
    return 1;
  }
  process.stdout.write(`${lines.join("\n")}\n`);
  return 0;
}

/**
 * The `verify` command: the athlos's scenarios' unit tests run through the project's runner; 1 for a checked fail.
 * @param {string} root
 * @param {SpecTexts} texts
 * @param {{athlos: string}} options
 * @returns {number}
 */
function _runVerify(root, texts, options) {
  const states = verify(root, texts, options.athlos);
  process.stdout.write(
    `${verifyLines(states, options.athlos, texts, showHeading(root, texts, options.athlos)).join("\n")}\n`,
  );
  const bad = new Set([texts.verify.state.fail, texts.verify.state.missing]);
  return states.some((item) => item.checked && bad.has(item.state)) ? 1 : 0;
}

/**
 * The `pack` command: print what the review reads, then its findings; 1 when one is an error.
 * @param {string} root
 * @param {SpecTexts} texts
 * @param {{athlos: string, target: string | null}} options
 * @returns {number}
 */
function _runPack(root, texts, options) {
  const packed = pack(root, texts, options.athlos, options.target || readConfig(root, texts).defaultBranch);
  process.stdout.write(`${packed.lines.join("\n")}\n`);
  printFindings(packed.findings);
  return exitCode([...packed.findings]);
}

/**
 * The `land` command: preview the landing, or write it with `--apply`; it commits nothing.
 * @param {string} root
 * @param {SpecTexts} texts
 * @param {{athlos: string, apply: boolean}} options
 * @returns {number}
 */
function _runLand(root, texts, options) {
  const landing = planLanding(root, texts, options.athlos);
  if (options.apply) {
    applyLanding(root, texts, options.athlos);
  }
  const header = fill(texts.land[options.apply ? "applied" : "preview"], { athlos: options.athlos });
  const lines = [header, ...landing.lines, ...(options.apply ? commitLines(landing, texts) : [])];
  process.stdout.write(`${lines.join("\n")}\n`);
  return 0;
}

/**
 * The `rename` command: preview a requirement's new name, or write it with `--apply`; it commits nothing.
 * @param {string} root
 * @param {SpecTexts} texts
 * @param {{athlos: string, name: string, apply: boolean}} options `athlos` holds the requirement, `<spec>#R<n>`
 * @returns {number}
 */
function _runRename(root, texts, options) {
  const rename = planRename(root, texts, options.athlos, options.name);
  if (options.apply) {
    applyRename(rename);
  }
  const header = renameHeader(rename, texts, options.athlos, options.name, { applied: options.apply });
  process.stdout.write(`${[header, ...rename.lines].join("\n")}\n`);
  return 0;
}

/**
 * Print the one line a failure to run is, and answer its exit code; a crash that is none of the expected ones is rethrown.
 * @param {unknown} exc
 * @param {SpecTexts} texts
 * @returns {number}
 */
function _refusal(exc, texts) {
  const expected = exc instanceof SpecError || exc instanceof RecordError || exc instanceof DataFileError;
  if (!expected && exceptionClassName(exc) !== "ValueError") {
    throw exc;
  }
  const message = /** @type {Error} */ (exc).message;
  process.stdout.write(`${message.startsWith("error:") ? message : fill(texts.errors.record, { exc: message })}\n`);
  return 2;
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
  process.exitCode = main();
}
