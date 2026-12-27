/**
 * Delivery: carry one line to one peer's endpoint over a ladder of channels (ADR 0034/D22) — the
 * JavaScript twin of `tools/model_routing/delivery.py` (ADR 0020 D01). The Python module is the
 * spec: the same attempts, the same reasons, the same argument lists to the wrapper, the same inbox
 * files. The channels, their order, their bounds and the texts are the shared
 * `tools/model_routing/delivery.json`. This module knows nothing of briefs, reports, styles or who
 * may receive work: that is `route.mjs`'s. A terminal is typed into only between two turns; no
 * forced send, key or interrupt is used. Argument lists only, never a shell.
 *
 * Twin notes (`meta/conformance/DIVERGENCES.md`, DV50):
 * - the text of an operating-system error (the inbox cannot be written, the wrapper cannot be
 *   started) is Node's own;
 * - a dataclass becomes a frozen class whose constructor takes its fields as one object; a stored
 *   identity is spelled with the Python's snake_case keys (`Identity.toRecord`).
 */

import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import { posix } from "node:path";

import { embeddedTreeRoot } from "../../akmon/_tree.mjs";
import { fill, read } from "../../common/jsondata.mjs";
import {
  floatRepr,
  isDict,
  isOSError,
  pyPath,
  pyRepr,
  pyStr,
  pyStrip,
  truthy,
  writeAtomically,
} from "../../common/pyvalue.mjs";
import { sha256Hex } from "../../common/sha256.mjs";
import { which } from "./routing.mjs";

/** What one attempt on one channel came to. */
export const Result = Object.freeze({
  SENT: "sent",
  HANDED: "handed",
  DEFERRED: "deferred",
  UNAVAILABLE: "unavailable",
});

/**
 * One rung of the ladder, as `delivery.json` spells it.
 * @typedef {{channel: string, endpoint: "" | "native" | "terminal" | "inbox", senders?: string[],
 *   needs_measurement: boolean, measured?: Record<string, string>, ack_bound_s: number,
 *   call_bound_s: number}} Rung
 */

/**
 * The keys of `tools/model_routing/delivery.json`.
 * @typedef {object} DeliveryData
 * @property {Rung[]} rungs
 * @property {{program: string, send: string[], send_when: Record<string, string[]>, get: string[], run: string[],
 *   live_state: string, deferred_exit: number[], deferred_kinds: string[], get_bound_s: number,
 *   run_bound_s: number}} wrapper
 * @property {{harnesses: Record<string, {argv: string[], model: string[]}>, idle_state: string,
 *   idle_wait_s: number, poll_s: number}} start
 * @property {Record<string, string>} texts
 */

/** Where a line can go: the peer's harness, the sender's, and the channels the peer has (empty: not). */
export class Endpoint {
  /** @param {{harness: string, sender?: string, native?: string, terminal?: string, inbox?: string}} fields */
  constructor({ harness, sender = "", native = "", terminal = "", inbox = "" }) {
    this.harness = harness;
    this.sender = sender;
    this.native = native;
    this.terminal = terminal;
    this.inbox = inbox;
    Object.freeze(this);
  }
}

/** One channel's answer. */
export class Attempt {
  /**
   * @param {string} channel
   * @param {string} result one of `Result`
   * @param {string} [reason]
   */
  constructor(channel, result, reason = "") {
    this.channel = channel;
    this.result = result;
    this.reason = reason;
    Object.freeze(this);
  }
}

/** The channels an endpoint is offered, highest first, and the gaps: channels it has that are not offered. */
export class Ladder {
  /**
   * @param {readonly string[]} channels
   * @param {readonly string[]} gaps
   */
  constructor(channels, gaps) {
    this.channels = channels;
    this.gaps = gaps;
    Object.freeze(this);
  }
}

/** The identity's fields: the record's key, and the property it is held in. */
const IDENTITY_FIELDS = Object.freeze([
  ["address", "address"],
  ["pid", "pid"],
  ["created_ms", "createdMs"],
  ["app", "app"],
  ["program", "program"],
  ["program_pid", "programPid"],
  ["cwd", "cwd"],
]);

/** What tells a terminal's session from another one; an empty or zero field is one the wrapper did not say. */
export class Identity {
  /**
   * @param {{address?: string, pid?: number, createdMs?: number, app?: string, program?: string,
   *   programPid?: number, cwd?: string}} [fields]
   */
  constructor({ address = "", pid = 0, createdMs = 0, app = "", program = "", programPid = 0, cwd = "" } = {}) {
    this.address = address;
    this.pid = pid;
    this.createdMs = createdMs;
    this.app = app;
    this.program = program;
    this.programPid = programPid;
    this.cwd = cwd;
    Object.freeze(this);
  }

  /**
   * The identity a peer record stores.
   * @param {Record<string, any>} record
   * @returns {Identity}
   */
  static fromRecord(record) {
    return new Identity(Object.fromEntries(IDENTITY_FIELDS.map(([key, name]) => [name, record[key]])));
  }

  /**
   * The identity as a peer record stores it.
   * @returns {Record<string, string | number>}
   */
  toRecord() {
    const self = /** @type {Record<string, any>} */ (this);
    return Object.fromEntries(IDENTITY_FIELDS.map(([key, name]) => [key, self[name]]));
  }

  /**
   * Whether a field both sides know disagrees.
   * @param {Identity} other
   * @returns {boolean}
   */
  differs(other) {
    const mine = this.toRecord();
    const theirs = other.toRecord();
    return Object.keys(mine).some((key) => mine[key] && theirs[key] && mine[key] !== theirs[key]);
  }
}

/** @typedef {(endpoint: Endpoint, line: string, bound: number) => Attempt} Adapter */

/**
 * The ladder, the wrapper's argument lists and the texts (`delivery.json`), read on the call.
 * @returns {DeliveryData}
 */
export function readData() {
  return /** @type {DeliveryData} */ (read(pyPath(embeddedTreeRoot(), "tools", "model_routing", "delivery.json")));
}

/**
 * @param {string} channel
 * @param {DeliveryData} data
 * @returns {Rung}
 */
function _rung(channel, data) {
  return /** @type {Rung} */ (data.rungs.find((rung) => rung.channel === channel));
}

/**
 * The channels `endpoint` is offered, in the ladder's order; the floor (no endpoint needed) is always one.
 * @param {Endpoint} endpoint
 * @param {DeliveryData} data
 * @returns {Ladder}
 */
export function ladder(endpoint, data) {
  /** @type {string[]} */
  const channels = [];
  /** @type {string[]} */
  const gaps = [];
  for (const rung of data.rungs) {
    const { channel } = rung;
    if (rung.endpoint && !endpoint[rung.endpoint]) {
      continue;
    }
    const values = { channel, harness: endpoint.harness, senders: (rung.senders ?? []).join(", ") };
    if (rung.needs_measurement && !Object.hasOwn(rung.measured ?? {}, endpoint.harness)) {
      gaps.push(fill(data.texts.gap_unmeasured, values));
    } else if (rung.senders !== undefined && !rung.senders.includes(endpoint.sender)) {
      gaps.push(fill(data.texts.gap_sender, values));
    } else {
      channels.push(channel);
    }
  }
  return new Ladder(channels, gaps);
}

/**
 * How long `channel` waits for an acknowledgement, in seconds.
 * @param {string} channel
 * @param {DeliveryData} data
 * @returns {number}
 */
export function boundOf(channel, data) {
  return _rung(channel, data).ack_bound_s;
}

/**
 * `channels` from the one a next send starts at.
 *
 * A channel first tried longer ago than its bound, with nothing to show, is exhausted, and so is
 * every channel above it. The last channel is never dropped.
 * @param {readonly string[]} channels
 * @param {Record<string, number>} firstTried
 * @param {number} now
 * @param {DeliveryData} data
 * @returns {string[]}
 */
export function remaining(channels, firstTried, now, data) {
  let start = 0;
  for (const [index, channel] of channels.entries()) {
    if (Object.hasOwn(firstTried, channel) && now - firstTried[channel] > boundOf(channel, data)) {
      start = index + 1;
    }
  }
  return channels.slice(Math.min(start, channels.length - 1));
}

/**
 * Try `channels` in order and stop at the first that is not `unavailable`; return every attempt.
 * @param {Endpoint} endpoint
 * @param {string} line
 * @param {{channels: readonly string[], adapters: Record<string, Adapter>, data: DeliveryData}} over
 * @returns {Attempt[]}
 */
export function deliver(endpoint, line, { channels, adapters, data }) {
  /** @type {Attempt[]} */
  const attempts = [];
  for (const channel of channels) {
    const adapter = Object.hasOwn(adapters, channel) ? adapters[channel] : unavailable(channel, data.texts.no_adapter);
    const attempt = adapter(endpoint, line, _rung(channel, data).call_bound_s);
    attempts.push(attempt);
    if (attempt.result !== Result.UNAVAILABLE) {
      break;
    }
  }
  return attempts;
}

/**
 * An adapter for a channel already known to be out: it answers `unavailable` with `reason`.
 * @param {string} channel
 * @param {string} reason
 * @returns {Adapter}
 */
export function unavailable(channel, reason) {
  return () => new Attempt(channel, Result.UNAVAILABLE, reason);
}

/** The wrapper gave no answer within the bound. */
class WrapperTimeoutError extends Error {}

/** The wrapper is not on `PATH`, or could not be started. */
class WrapperStartError extends Error {}

/**
 * The wrapper's answer: its exit status, the JSON object it printed and why it failed.
 * @typedef {{returncode: number, document: Record<string, any>, reason: string}} Ran
 */

/**
 * @param {Record<string, any>} document
 * @returns {string}
 */
function _sessionState(document) {
  return pyStr(document.status?.state || "");
}

/**
 * The first of the two streams that is one JSON object, or an empty one.
 * @param {readonly string[]} streams
 * @returns {Record<string, any>}
 */
function _documentOf(streams) {
  for (const text of streams) {
    try {
      const parsed = JSON.parse(text);
      if (isDict(parsed)) {
        return /** @type {Record<string, any>} */ (parsed);
      }
    } catch (error) {
      if (!(error instanceof SyntaxError)) {
        throw error;
      }
    }
  }
  return {};
}

/**
 * Why `spawnSync` gave no result, worded as Python's exception for a timeout.
 * @param {Error} error
 * @param {readonly string[]} argv
 * @param {number} bound
 * @returns {Error}
 */
function _runFailure(error, argv, bound) {
  if (/** @type {NodeJS.ErrnoException} */ (error).code === "ETIMEDOUT") {
    return new WrapperTimeoutError(`Command '${pyRepr([...argv])}' timed out after ${floatRepr(bound)} seconds`);
  }
  return new WrapperStartError(error.message);
}

/**
 * The exit status, the JSON object and the reason of a finished wrapper command.
 * @param {import("node:child_process").SpawnSyncReturns<Buffer>} done
 * @returns {Ran}
 */
function _ranOf(done) {
  const signals = /** @type {Record<string, number>} */ (os.constants.signals);
  const returncode = done.status ?? -(signals[done.signal ?? ""] ?? 0);
  const out = done.stdout.toString("utf8");
  const err = done.stderr.toString("utf8");
  const document = _documentOf([out, err]);
  const { error } = document;
  const said = isDict(error) ? pyStr(error.message || error.kind || "") : "";
  return { returncode, document, reason: said || pyStrip(err) || `exit ${returncode}` };
}

/**
 * @param {unknown} value
 * @returns {string} `str(value or "")`
 */
function _said(value) {
  return pyStr(value || "");
}

/**
 * @param {unknown} value
 * @returns {number} `int(value or 0)`
 */
function _count(value) {
  return Math.trunc(Number(value || 0));
}

/**
 * @param {Record<string, any>} document the wrapper's account of a live terminal
 * @returns {Identity}
 */
function _identityOf(document) {
  const foreground = document.foreground || {};
  const argv = truthy(foreground.argv) ? foreground.argv : [];
  return new Identity({
    address: _said(document.address),
    pid: _count(document.pid),
    createdMs: _count(document.created_ms),
    app: _said((document.status || {}).app),
    program: argv.length > 0 ? posix.basename(pyStr(argv[0])) : "",
    programPid: _count(foreground.pid),
    cwd: _said(foreground.cwd || document.cwd),
  });
}

/** The terminal wrapper (`hc`): send, look, start. Every option it is given comes from the data file. */
export class Wrapper {
  /**
   * @param {Record<string, string | undefined>} env
   * @param {DeliveryData} data
   */
  constructor(env, data) {
    this.env = { ...env };
    this.data = data;
  }

  /**
   * Run one wrapper command.
   * @param {"send" | "get" | "run"} key
   * @param {Record<string, string>} values
   * @param {{bound: number, extra?: readonly string[]}} run
   * @returns {Ran}
   * @throws {WrapperStartError} the wrapper is not on `PATH`, or could not be started
   * @throws {WrapperTimeoutError} no answer within `bound`
   */
  _run(key, values, { bound, extra = [] }) {
    const spec = this.data.wrapper;
    const program = which(spec.program, this.env.PATH ?? "");
    if (program === null) {
      throw new WrapperStartError(fill(this.data.texts.wrapper_missing, { program: spec.program }));
    }
    const args = [...spec[key].map((item) => fill(item, values)), ...extra];
    const done = spawnSync(program, args, {
      env: this.env,
      stdio: ["ignore", "pipe", "pipe"],
      timeout: Math.round(bound * 1000),
      killSignal: "SIGKILL",
      maxBuffer: Infinity,
    });
    if (done.error !== undefined) {
      throw _runFailure(done.error, [program, ...args], bound);
    }
    return _ranOf(done);
  }

  /**
   * @param {string} reason
   * @returns {string}
   */
  _failed(reason) {
    return fill(this.data.texts.wrapper_failed, { program: this.data.wrapper.program, reason });
  }

  /**
   * Why nothing may be typed into a session in `state`, or `null` between two turns.
   * @param {string} terminal
   * @param {string} state
   * @returns {Attempt | null}
   */
  _heldBack(terminal, state) {
    const { texts } = this.data;
    if (!state) {
      return new Attempt("wrapper", Result.UNAVAILABLE, fill(texts.wrapper_no_session, { terminal }));
    }
    if (!Object.hasOwn(this.data.wrapper.send_when, state)) {
      return new Attempt("wrapper", Result.DEFERRED, texts.wrapper_busy);
    }
    return null;
  }

  /**
   * Type `line` into the endpoint's terminal, only between two turns of its session.
   *
   * `done` is a finished turn nobody has looked at yet: the wrapper's own condition cannot name
   * it, so it is looked up first. A turn that starts in between only queues the line, and the
   * wrapper itself refuses a session that is blocked on a dialog.
   * @param {Endpoint} endpoint
   * @param {string} line
   * @param {number} bound
   * @returns {Attempt}
   */
  send(endpoint, line, bound) {
    const { document, reason } = this._look(endpoint.terminal);
    if (document === null) {
      return new Attempt("wrapper", Result.UNAVAILABLE, reason);
    }
    const state = _sessionState(document);
    return this._heldBack(endpoint.terminal, state) ?? this._type(endpoint.terminal, line, { state, bound });
  }

  /**
   * @param {string} terminal
   * @param {string} line
   * @param {{state: string, bound: number}} when
   * @returns {Attempt}
   */
  _type(terminal, line, { state, bound }) {
    const { texts, wrapper: spec } = this.data;
    let ran;
    try {
      ran = this._run("send", { terminal, line }, { bound, extra: spec.send_when[state] });
    } catch (exc) {
      if (exc instanceof WrapperTimeoutError) {
        const values = { program: spec.program, seconds: String(bound) };
        return new Attempt("wrapper", Result.DEFERRED, fill(texts.wrapper_timeout, values));
      }
      if (exc instanceof WrapperStartError) {
        return new Attempt("wrapper", Result.UNAVAILABLE, exc.message);
      }
      throw exc;
    }
    if (ran.returncode === 0) {
      return new Attempt("wrapper", Result.SENT, fill(texts.wrapper_sent, { terminal }));
    }
    const { error } = ran.document;
    const kind = isDict(error) ? error.kind : null;
    if (spec.deferred_exit.includes(ran.returncode) || spec.deferred_kinds.includes(/** @type {string} */ (kind))) {
      return new Attempt("wrapper", Result.DEFERRED, texts.wrapper_busy);
    }
    return new Attempt("wrapper", Result.UNAVAILABLE, this._failed(ran.reason));
  }

  /**
   * The live terminal's document, or `null` with why there is none.
   * @param {string} terminal
   * @returns {{document: Record<string, any>, reason: ""} | {document: null, reason: string}}
   */
  _look(terminal) {
    const spec = this.data.wrapper;
    let ran;
    try {
      ran = this._run("get", { terminal }, { bound: spec.get_bound_s });
    } catch (exc) {
      if (exc instanceof WrapperStartError || exc instanceof WrapperTimeoutError) {
        return { document: null, reason: this._failed(exc.message) };
      }
      throw exc;
    }
    if (ran.returncode !== 0) {
      return { document: null, reason: this._failed(ran.reason) };
    }
    if (ran.document.state !== spec.live_state) {
      return { document: null, reason: fill(this.data.texts.wrapper_not_live, { terminal }) };
    }
    return { document: ran.document, reason: "" };
  }

  /**
   * What identifies the session in `terminal` now, or `null` with why it cannot be seen.
   * @param {string} terminal
   * @returns {{identity: Identity | null, reason: string}}
   */
  identify(terminal) {
    const { document, reason } = this._look(terminal);
    if (document === null) {
      return { identity: null, reason };
    }
    return { identity: _identityOf(document), reason: "" };
  }

  /**
   * The session's own status (`idle`, `working`, ...), or an empty string when it has none.
   * @param {string} terminal
   * @returns {string}
   */
  state(terminal) {
    return _sessionState(this._look(terminal).document ?? {});
  }

  /**
   * The session's turn count, or null when the terminal cannot be seen or names no count.
   *
   * The wrapper counts the turns, not their author: a count that moved says only that perhaps
   * someone wrote there (design §3.6). A number with no fractional part counts, however it is
   * written, up to the last integer a double spells exactly; past it there is no count.
   * @param {string} terminal
   * @returns {number | null}
   */
  turns(terminal) {
    const turn = (this._look(terminal).document ?? {}).turn;
    return typeof turn === "number" && Number.isInteger(turn) && turn <= Number.MAX_SAFE_INTEGER ? turn : null;
  }

  /**
   * Start `argv` in a new background terminal: its address, or an empty one with why.
   * @param {string} name
   * @param {string} cwd
   * @param {readonly string[]} argv
   * @returns {{address: string, reason: string}}
   */
  start(name, cwd, argv) {
    let ran;
    try {
      ran = this._run("run", { name, cwd }, { bound: this.data.wrapper.run_bound_s, extra: argv });
    } catch (exc) {
      if (exc instanceof WrapperStartError || exc instanceof WrapperTimeoutError) {
        return { address: "", reason: this._failed(exc.message) };
      }
      throw exc;
    }
    if (ran.returncode !== 0) {
      return { address: "", reason: this._failed(ran.reason) };
    }
    return { address: pyStr(ran.document.address || name), reason: "" };
  }
}

/**
 * The argv of an interactive session of `harness`, or `null` when the data declares none.
 * @param {string} harness
 * @param {string | null} model
 * @param {DeliveryData} data
 * @returns {string[] | null}
 */
export function startArgv(harness, model, data) {
  if (!Object.hasOwn(data.start.harnesses, harness)) {
    return null;
  }
  const row = data.start.harnesses[harness];
  const extra = model ? row.model.map((item) => fill(item, { model })) : [];
  return [...row.argv, ...extra];
}

/**
 * @param {DeliveryData} data
 * @returns {Adapter}
 */
function _native(data) {
  return () => new Attempt("native", Result.HANDED, data.texts.native_handed);
}

/**
 * @param {DeliveryData} data
 * @returns {Adapter}
 */
function _manual(data) {
  return () => new Attempt("manual", Result.HANDED, data.texts.manual_handed);
}

/**
 * @param {DeliveryData} data
 * @returns {Adapter}
 */
function _inbox(data) {
  return (endpoint, line) => {
    // Named by the line, so a repeated send of the same line is one file.
    const path = pyPath(endpoint.inbox, `${sha256Hex(line).slice(0, 12)}.md`);
    try {
      fs.mkdirSync(endpoint.inbox, { recursive: true });
      writeAtomically(path, `${line}\n`);
    } catch (exc) {
      if (!isOSError(exc)) {
        throw exc;
      }
      const reason = fill(data.texts.inbox_failed, { reason: /** @type {Error} */ (exc).message });
      return new Attempt("inbox", Result.UNAVAILABLE, reason);
    }
    return new Attempt("inbox", Result.SENT, fill(data.texts.inbox_written, { path }));
  };
}

/**
 * One adapter per channel of the ladder, the wrapper's through `wrapper`.
 * @param {Wrapper} wrapper
 * @param {DeliveryData} data
 * @param {readonly string[]} [excluded]
 * @returns {Record<string, Adapter>}
 */
export function defaultAdapters(wrapper, data, excluded = []) {
  /** @type {Record<string, Adapter>} */
  const adapters = {
    native: _native(data),
    wrapper: (endpoint, line, bound) => wrapper.send(endpoint, line, bound),
    inbox: _inbox(data),
    manual: _manual(data),
  };
  return Object.fromEntries(Object.entries(adapters).filter(([name]) => !excluded.includes(name)));
}
