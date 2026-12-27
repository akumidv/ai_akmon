/**
 * node:test for `js/tools/model_routing/delivery.mjs`, the twin of `meta/tests/test_delivery.py`
 * (specification R9 and R11). No real session.
 */

import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

import { embeddedTreeRoot } from "../../akmon/_tree.mjs";
import { tempDir } from "../../common/temp_dir.test.mjs";
import {
  Endpoint,
  Identity,
  Wrapper,
  defaultAdapters,
  deliver,
  ladder,
  readData,
  remaining,
  startArgv,
} from "./delivery.mjs";
import { FakeHc, terminal } from "./routekit.test.mjs";

const DATA = readData();
const LINE = "Read the brief at /p/BRIEF.md.";

/**
 * @param {FakeHc} hc
 * @param {string} [searched]
 */
function adaptersOf(hc, searched = `${hc.folder}:/usr/bin:/bin`) {
  return defaultAdapters(new Wrapper({ PATH: searched }, DATA), DATA);
}

/**
 * @param {Endpoint} endpoint
 * @param {Record<string, import("./delivery.mjs").Adapter>} adapters
 */
function carry(endpoint, adapters) {
  const offered = ladder(endpoint, DATA);
  return deliver(endpoint, LINE, { channels: offered.channels, adapters, data: DATA });
}

/** @param {import("./delivery.mjs").Attempt[]} attempts */
function results(attempts) {
  return attempts.map((item) => [item.channel, item.result]);
}

function scratch() {
  const folder = tempDir("delivery-test-");
  return { folder, hc: new FakeHc(path.join(folder, "bin")), inbox: path.join(folder, "inbox") };
}

test("an unavailable channel is skipped", () => {
  const { folder, hc, inbox } = scratch();
  const endpoint = new Endpoint({ harness: "claude", terminal: "t1", inbox });
  const attempts = carry(endpoint, adaptersOf(hc, path.join(folder, "nowhere")));
  assert.deepEqual(results(attempts), [
    ["wrapper", "unavailable"],
    ["inbox", "sent"],
  ]);
  assert.match(attempts[0].reason, /not on PATH/);
  assert.deepEqual(
    fs.readdirSync(inbox).map((name) => fs.readFileSync(path.join(inbox, name), "utf8")),
    [`${LINE}\n`],
  );
  assert.deepEqual(hc.calls(), []);
});

test("the manual send is the floor", () => {
  const { hc } = scratch();
  const endpoint = new Endpoint({ harness: "opencode" });
  assert.deepEqual(ladder(endpoint, DATA).channels, ["manual"]);
  assert.deepEqual(results(carry(endpoint, adaptersOf(hc))), [["manual", "handed"]]);
  assert.deepEqual(remaining(["manual"], { manual: 0 }, 10 ** 9, DATA), ["manual"]);
});

test("a busy peer is deferred", () => {
  const { hc, inbox } = scratch();
  const endpoint = new Endpoint({ harness: "claude", terminal: "t1", inbox });
  for (const state of ["working", "blocked"]) {
    hc.set({ t1: terminal("t1", { app: "claude-code", state }) });
    assert.deepEqual(results(carry(endpoint, adaptersOf(hc))), [["wrapper", "deferred"]]);
  }
  assert.deepEqual(hc.calls("send"), []);
  // A turn that started after the look: the wrapper's own condition refuses the send.
  hc.set({ t1: terminal("t1", { app: "claude-code", state: "idle" }) }, { send: 10 });
  assert.deepEqual(results(carry(endpoint, adaptersOf(hc))), [["wrapper", "deferred"]]);
  assert.deepEqual(hc.calls("send"), [["send", "t1", LINE, "--json", "--if", "idle"]]);
  assert.equal(fs.existsSync(inbox), false);
  assert.ok(!hc.calls().flat().includes("--force"));
  assert.ok(!hc.calls().some((call) => call[0] === "keys" || call[0] === "interrupt"));
});

test("a finished turn takes the next line", () => {
  const { hc } = scratch();
  hc.set({ t1: terminal("t1", { app: "claude-code", state: "done" }) });
  const attempts = carry(new Endpoint({ harness: "claude", terminal: "t1" }), adaptersOf(hc));
  assert.deepEqual(results(attempts), [["wrapper", "sent"]]);
  assert.deepEqual(hc.calls("send"), [["send", "t1", LINE, "--json"]]);
});

test("a terminal without a session is never typed into, and a missing one is unavailable", () => {
  const { hc } = scratch();
  hc.set({ t1: terminal("t1", { program: "bash" }) });
  for (const address of ["t1", "t7"]) {
    const attempts = carry(new Endpoint({ harness: "claude", terminal: address }), adaptersOf(hc));
    assert.deepEqual(results(attempts), [
      ["wrapper", "unavailable"],
      ["manual", "handed"],
    ]);
  }
  assert.deepEqual(hc.calls("send"), []);
});

test("an error without a message falls back to the exit status", () => {
  const { folder, hc } = scratch();
  fs.writeFileSync(path.join(folder, "bin", "hc"), "#!/bin/sh\necho '{\"error\": {}}'\nexit 7\n", { mode: 0o755 });
  const attempts = carry(new Endpoint({ harness: "claude", terminal: "t1" }), adaptersOf(hc));
  assert.equal(attempts[0].reason, "hc: exit 7");
});

test("a native channel is only offered between claude sessions", () => {
  const peer = new Endpoint({ harness: "claude", sender: "claude", native: "peer-session" });
  assert.deepEqual(ladder(peer, DATA).channels, ["native", "manual"]);
  const other = ladder(new Endpoint({ harness: "claude", sender: "codex", native: "peer-session" }), DATA);
  assert.deepEqual(other.channels, ["manual"]);
  assert.match(other.gaps[0], /native/);
});

test("every measured row names a measurement", () => {
  const text = fs.readFileSync(path.join(embeddedTreeRoot(), "meta", "MEASUREMENTS.md"), "utf8");
  for (const rung of DATA.rungs.filter((item) => item.needs_measurement)) {
    const rows = Object.values(rung.measured ?? {});
    assert.ok(rows.length > 0);
    for (const row of rows) {
      assert.ok(text.includes(`- ${row} ·`), row);
    }
  }
});

test("the turn count is read from the terminal", () => {
  const { hc } = scratch();
  const wrapper = new Wrapper({ PATH: `${hc.folder}:/usr/bin:/bin` }, DATA);
  hc.set({ t1: { ...terminal("t1", { app: "claude-code", state: "idle" }), turn: 7 } });
  assert.equal(wrapper.turns("t1"), 7);
  hc.set({ t1: { ...terminal("t1", { app: "claude-code", state: "idle" }), turn: 7.0 } });
  assert.equal(wrapper.turns("t1"), 7);
  hc.set({ t1: { ...terminal("t1", { app: "claude-code", state: "idle" }), turn: 7.5 } });
  assert.equal(wrapper.turns("t1"), null);
  hc.set({ t1: terminal("t1", { app: "claude-code", state: "idle" }) });
  assert.equal(wrapper.turns("t1"), null);
  hc.set({ t1: { ...terminal("t1", { app: "claude-code", state: "idle" }), turn: "7" } });
  assert.equal(wrapper.turns("t1"), null);
  assert.equal(wrapper.turns("t7"), null);
});

test("identity differs only on fields both know", () => {
  const stored = new Identity({ address: "t1", pid: 10, program: "codex", programPid: 5 });
  const same = new Identity({ address: "t1", pid: 10, app: "codex", program: "codex", programPid: 5 });
  assert.equal(stored.differs(same), false);
  assert.equal(stored.differs(new Identity({ address: "t1", pid: 10, program: "codex", programPid: 6 })), true);
});

test("the start argv is data", () => {
  assert.deepEqual(startArgv("codex", "gpt-x", DATA), ["codex", "--model", "gpt-x"]);
  assert.deepEqual(startArgv("claude", null, DATA), ["claude"]);
  assert.equal(startArgv("pi", null, DATA), null);
  for (const row of Object.values(DATA.start.harnesses)) {
    assert.ok(![...row.argv, ...row.model].some((item) => item.includes("dangerous") || item.includes("yolo")));
  }
});
