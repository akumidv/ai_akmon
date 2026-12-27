/**
 * node:test for `js/tools/model_routing/session_fill.mjs` — the twin of
 * `meta/tests/test_session_fill.py`. The cases and literals are the Python's, so a drift in either
 * twin shows as a failing literal. Every record here is written by the test: the reader finds the
 * peer's session among the project's, picks the one whose own tool call acknowledges the
 * assignment, and reads the fill off its newest model call or compaction.
 */

import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

import { mungedProjectDir, transcriptsDir } from "../../common/transcripts.mjs";
import { tempDir } from "../../common/temp_dir.test.mjs";
import { MANY_RECORDS, NO_FILL, NO_READER, NO_RECORD, FillRequest, peerFill } from "./session_fill.mjs";

/** A fresh scratch directory. */
function scratch() {
  return tempDir("session-fill-");
}

const SINCE = new Date(1000 * 1000);

/**
 * One JSONL file, each record a line, stamped after the request's `since`.
 * @param {string} file
 * @param {Record<string, unknown>[]} records
 */
function write(file, records) {
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, records.map((record) => JSON.stringify(record)).join("\n") + "\n");
  fs.utimesSync(file, 5000, 5000);
}

/**
 * @param {string} dir
 * @param {Record<string, unknown>} [overrides]
 */
function request(dir, overrides = {}) {
  return new FillRequest({
    layout: "chats",
    root: path.join(dir, "proj"),
    since: SINCE,
    acks: ["ACK call-0123456789 1"],
    sessionId: "",
    claudeHome: null,
    codexHome: null,
    qwenHome: path.join(dir, "home"),
    ...overrides,
  });
}

/**
 * The fill as a comparable tuple.
 * @param {import("./session_fill.mjs").Fill} result
 * @returns {[number | null, number | null, boolean, string]}
 */
function fill(result) {
  return [result.tokens, result.window, result.estimated, result.unknown];
}

/**
 * @param {string} dir
 * @param {string} name
 * @returns {string}
 */
function qwenChat(dir, name) {
  return path.join(dir, "home", "projects", mungedProjectDir(path.join(dir, "proj")), "chats", `${name}.jsonl`);
}

/**
 * @param {string} dir
 * @param {string} name
 * @returns {string}
 */
function claudeChat(dir, name) {
  return path.join(transcriptsDir(path.join(dir, "proj"), path.join(dir, "home")), `${name}.jsonl`);
}

/**
 * @param {string} dir
 * @returns {string}
 */
function codexChat(dir) {
  return path.join(dir, "home", "sessions", "r.jsonl");
}

/**
 * @param {string} [text]
 * @returns {Record<string, unknown>}
 */
const qwenAck = (text = "ACK call-0123456789 1") => ({
  type: "assistant",
  message: { parts: [{ functionCall: { id: "c1", name: "write_file", args: { content: text } } }] },
});

/**
 * @param {unknown} tokens
 * @param {unknown} window
 * @returns {Record<string, unknown>}
 */
const qwenCall = (tokens, window) => ({
  type: "assistant",
  model: "qwen4-35b",
  message: { parts: [{ text: "hi" }] },
  usageMetadata: { promptTokenCount: tokens },
  contextWindowSize: window,
});

/**
 * @param {unknown} tokens
 * @returns {Record<string, unknown>}
 */
const qwenCompact = (tokens) => ({
  type: "system",
  subtype: "chat_compression",
  systemPayload: { info: { newTokenCount: tokens } },
});

/**
 * @param {string} [text]
 * @returns {Record<string, unknown>}
 */
const claudeAck = (text = "ACK call-0123456789 1") => ({
  type: "assistant",
  message: { model: "claude-x", content: [{ type: "tool_use", id: "t1", name: "Write", input: { content: text } }] },
});

/**
 * @param {number} tokens
 * @returns {Record<string, unknown>}
 */
const claudeCall = (tokens) => ({
  type: "assistant",
  message: {
    model: "claude-x",
    content: [{ type: "text", text: "hi" }],
    usage: { input_tokens: tokens, cache_read_input_tokens: 0, cache_creation_input_tokens: 0 },
  },
});

/**
 * @param {number} tokens
 * @returns {Record<string, unknown>}
 */
const claudeCompact = (tokens) => ({
  type: "system",
  subtype: "compact_boundary",
  compactMetadata: { postTokens: tokens },
});

/**
 * @param {string} [text]
 * @returns {Record<string, unknown>}
 */
const codexAck = (text = "ACK call-0123456789 1") => ({
  type: "response_item",
  payload: { type: "function_call", name: "write_file", arguments: JSON.stringify({ content: text }) },
});

/**
 * @param {string} root
 * @param {string} session
 * @param {Record<string, unknown>[]} records
 * @returns {Record<string, unknown>[]}
 */
const codexRollout = (root, session, records) => [
  { type: "session_meta", payload: { id: session, cwd: root, source: "cli" } },
  ...records,
];

/**
 * @param {number} tokens
 * @param {number} window
 * @returns {Record<string, unknown>}
 */
const codexCall = (tokens, window) => ({
  type: "event_msg",
  payload: {
    type: "token_count",
    info: { last_token_usage: { input_tokens: tokens }, model_context_window: window },
  },
});

/**
 * @returns {Record<string, unknown>}
 */
const codexCompact = () => ({ type: "event_msg", payload: { type: "context_compacted" } });

// the three harnesses, read from their own record shapes

test("the qwen model call gives the fill and the window", () => {
  const dir = scratch();
  write(qwenChat(dir, "aaa"), [qwenAck(), qwenCall(30501, 1046528)]);
  assert.deepEqual(fill(peerFill(request(dir))), [30501, 1046528, false, ""]);
});

test("the claude model call gives the fill without a window", () => {
  const dir = scratch();
  write(claudeChat(dir, "aaa"), [claudeAck(), claudeCall(40000)]);
  const done = peerFill(request(dir, { layout: "messages", claudeHome: path.join(dir, "home"), qwenHome: null }));
  assert.deepEqual(fill(done), [40000, null, false, ""]);
});

test("the codex token count gives the fill and the window", () => {
  const dir = scratch();
  const root = path.join(dir, "proj");
  fs.mkdirSync(root, { recursive: true });
  write(codexChat(dir), codexRollout(root, "codex-mine", [codexAck(), codexCall(150000, 258400)]));
  const done = peerFill(request(dir, { layout: "rollout", codexHome: path.join(dir, "home"), qwenHome: null }));
  assert.deepEqual(fill(done), [150000, 258400, false, ""]);
});

// a compaction as the newest record

test("a qwen compaction is an estimate with the window of the call before it", () => {
  const dir = scratch();
  write(qwenChat(dir, "aaa"), [qwenCall(30501, 1046528), qwenAck(), qwenCompact(61648)]);
  assert.deepEqual(fill(peerFill(request(dir))), [61648, 1046528, true, ""]);
});

test("a claude compaction is an estimate too", () => {
  const dir = scratch();
  write(claudeChat(dir, "aaa"), [claudeAck(), claudeCompact(50000)]);
  const done = peerFill(request(dir, { layout: "messages", claudeHome: path.join(dir, "home"), qwenHome: null }));
  assert.deepEqual(fill(done), [50000, null, true, ""]);
});

test("a model call after a compaction wins", () => {
  const dir = scratch();
  write(qwenChat(dir, "aaa"), [qwenAck(), qwenCompact(61648), qwenCall(30501, 1046528)]);
  assert.deepEqual(fill(peerFill(request(dir))), [30501, 1046528, false, ""]);
});

test("a codex compaction without a token after it is unknown", () => {
  const dir = scratch();
  const root = path.join(dir, "proj");
  fs.mkdirSync(root, { recursive: true });
  write(codexChat(dir), codexRollout(root, "codex-mine", [codexAck(), codexCall(150000, 258400), codexCompact()]));
  const done = peerFill(request(dir, { layout: "rollout", codexHome: path.join(dir, "home"), qwenHome: null }));
  assert.equal(done.unknown, NO_FILL);
});

test("a codex token after a compaction is read", () => {
  const dir = scratch();
  const root = path.join(dir, "proj");
  fs.mkdirSync(root, { recursive: true });
  write(codexChat(dir), codexRollout(root, "codex-mine", [codexAck(), codexCompact(), codexCall(90000, 258400)]));
  const done = peerFill(request(dir, { layout: "rollout", codexHome: path.join(dir, "home"), qwenHome: null }));
  assert.deepEqual(fill(done), [90000, 258400, false, ""]);
});

// which record it is

test("two matching records are an unknown fill", () => {
  const dir = scratch();
  write(qwenChat(dir, "aaa"), [qwenAck(), qwenCall(1, 10)]);
  write(qwenChat(dir, "bbb"), [qwenAck(), qwenCall(2, 10)]);
  assert.equal(peerFill(request(dir)).unknown, MANY_RECORDS);
});

test("no match is an unknown fill", () => {
  const dir = scratch();
  write(qwenChat(dir, "aaa"), [qwenCall(1, 10)]);
  assert.equal(peerFill(request(dir)).unknown, NO_RECORD);
});

test("the calling session is never a candidate", () => {
  const dir = scratch();
  write(qwenChat(dir, "aaa"), [qwenAck(), qwenCall(1, 10)]);
  assert.equal(peerFill(request(dir, { sessionId: "aaa" })).unknown, NO_RECORD);
});

test("an id only in a user message is not a record", () => {
  const dir = scratch();
  const user = {
    type: "user",
    message: { parts: [{ text: "If the report already starts with ACK call-0123456789 1" }] },
  };
  write(qwenChat(dir, "aaa"), [user, qwenCall(1, 10)]);
  assert.equal(peerFill(request(dir)).unknown, NO_RECORD);
});

test("an earlier incarnation counts", () => {
  const dir = scratch();
  write(qwenChat(dir, "aaa"), [qwenAck("ACK call-0123456789 1"), qwenCall(1, 10)]);
  const done = peerFill(request(dir, { acks: ["ACK call-0123456789 1", "ACK call-0123456789 2"] }));
  assert.equal(done.tokens, 1);
});

test("a layout without a reader is unknown", () => {
  assert.equal(peerFill(request(scratch(), { layout: "" })).unknown, NO_READER);
});

// malformed records and lines

test("a malformed number is passed over", () => {
  const dir = scratch();
  write(qwenChat(dir, "aaa"), [qwenAck(), qwenCall(true, 10), qwenCall(-1, 10), qwenCall("12", 10), qwenCall(7, 10)]);
  assert.deepEqual(fill(peerFill(request(dir))), [7, 10, false, ""]);
});

test("a malformed window is an absent window", () => {
  const dir = scratch();
  write(qwenChat(dir, "aaa"), [qwenAck(), qwenCall(7, "big")]);
  assert.deepEqual(fill(peerFill(request(dir))), [7, null, false, ""]);
});

test("a malformed fill leaves the fill unknown", () => {
  const dir = scratch();
  write(qwenChat(dir, "aaa"), [qwenAck(), qwenCall(null, 10)]);
  assert.equal(peerFill(request(dir)).unknown, NO_FILL);
});

test("a torn line and a line that is not utf-8 are passed over", () => {
  const dir = scratch();
  const file = qwenChat(dir, "aaa");
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(
    file,
    Buffer.concat([
      Buffer.from(JSON.stringify(qwenAck()), "utf8"),
      Buffer.from("\n"),
      Buffer.from(JSON.stringify(qwenCall(7, 10)), "utf8"),
      Buffer.from('\n{"type": "assistant", "message"'), // torn: the harness was writing it
      Buffer.from("\n"),
      Buffer.from([0xff, 0xfe]),
      Buffer.from(" not utf-8\n"),
    ]),
  );
  fs.utimesSync(file, 5000, 5000);
  assert.deepEqual(fill(peerFill(request(dir))), [7, 10, false, ""]);
});

test("a window of zero is an absent window", () => {
  const dir = scratch();
  write(qwenChat(dir, "aaa"), [qwenAck(), qwenCall(1000, 0)]);
  assert.deepEqual(fill(peerFill(request(dir))), [1000, null, false, ""]);
});

test("a synthetic record is not a model call", () => {
  const dir = scratch();
  const synthetic = {
    type: "assistant",
    message: {
      model: "<synthetic>",
      usage: { input_tokens: 0, cache_read_input_tokens: 0, cache_creation_input_tokens: 0 },
    },
  };
  write(claudeChat(dir, "aaa"), [claudeAck(), synthetic]);
  const done = peerFill(request(dir, { layout: "messages", claudeHome: path.join(dir, "home"), qwenHome: null }));
  assert.equal(done.unknown, NO_FILL);
});

test("a line that throws the reader is passed over", () => {
  const dir = scratch();
  const file = qwenChat(dir, "aaa");
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const lines = [
    JSON.stringify(qwenAck()),
    JSON.stringify(qwenCall(7, 10)),
    `{"type": "assistant", "usageMetadata": {"promptTokenCount": ${"9".repeat(5000)}}}`,
    `{"a":${"[".repeat(20000)}${"]".repeat(20000)}}`,
  ];
  fs.writeFileSync(file, lines.join("\n") + "\n");
  fs.utimesSync(file, 5000, 5000);
  assert.deepEqual(fill(peerFill(request(dir))), [7, 10, false, ""]);
});

test("a number with no fractional part counts however written", () => {
  const dir = scratch();
  const file = qwenChat(dir, "aaa");
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const ack = JSON.stringify(qwenAck());
  /**
   * @param {string} tokens
   */
  const call = (tokens) =>
    `{"type": "assistant", "usageMetadata": {"promptTokenCount": ${tokens}}, "contextWindowSize": 10}`;
  /**
   * @param {string} tokens
   */
  const withCall = (tokens) => {
    fs.writeFileSync(file, `${ack}\n${call(tokens)}\n`);
    fs.utimesSync(file, 5000, 5000);
  };
  // 2000.0 and 2e5: numbers with no fractional part, however they are written
  withCall("2000.0");
  assert.deepEqual(fill(peerFill(request(dir))), [2000, 10, false, ""]);
  withCall("2e5");
  assert.deepEqual(fill(peerFill(request(dir))), [200000, 10, false, ""]);
  // over the safe bound, or with a fraction: malformed
  withCall("9007199254740993");
  assert.equal(peerFill(request(dir)).unknown, NO_FILL);
  withCall("2000.5");
  assert.equal(peerFill(request(dir)).unknown, NO_FILL);
});

test("a file that cannot be read is not a candidate", () => {
  const dir = scratch();
  const gone = qwenChat(dir, "aaa");
  write(gone, [qwenAck(), qwenCall(1, 10)]);
  write(qwenChat(dir, "bbb"), [qwenCall(2, 10)]); // no ack: never a candidate
  fs.chmodSync(gone, 0o000);
  try {
    assert.equal(peerFill(request(dir)).unknown, NO_RECORD);
  } finally {
    fs.chmodSync(gone, 0o644);
  }
});
