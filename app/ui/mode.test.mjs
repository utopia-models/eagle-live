import test from "node:test";
import assert from "node:assert/strict";
import { MODES, modeOf, nextMode, cycle, fromReadBack, labelOf } from "./mode.js";

test("the three modes read as ears/mouth pairs", () => {
  assert.deepEqual(MODES.map((m) => [m.label, m.ears, m.mouth]),
    [["Live", true, true], ["Listen only", true, false], ["Idle", false, false]]);
  assert.equal(modeOf(true, true), "conversation");
  assert.equal(modeOf(true, false), "recording");
  assert.equal(modeOf(false, false), "idle");
  assert.equal(modeOf(false, true), "idle", "a voice nobody hears is not a mode");
});

test("Alt+E: ears on goes Idle, ears off goes Listen only", () => {
  assert.equal(nextMode(true, true, "ears"), "idle");
  assert.equal(nextMode(true, false, "ears"), "idle");
  assert.equal(nextMode(false, false, "ears"), "recording");
});

test("Alt+M: voice on goes Listen only, voice off goes Live (ears come on with it)", () => {
  assert.equal(nextMode(true, true, "mouth"), "recording");
  assert.equal(nextMode(true, false, "mouth"), "conversation");
  assert.equal(nextMode(false, false, "mouth"), "conversation");
});

test("an unknown switch throws", () => assert.throws(() => nextMode(true, true, "x")));

test("cycle wraps both ways", () => {
  assert.equal(cycle("conversation"), "recording");
  assert.equal(cycle("recording"), "idle");
  assert.equal(cycle("idle"), "conversation");
  assert.equal(cycle("conversation", -1), "idle");
  assert.equal(cycle(null), "conversation", "from an unknown mode, the first step is Live");
});

test("a read-back is only what the gateway said", () => {
  assert.deepEqual(fromReadBack({ mode: "recording", ears: true, mouth: false }), { mode: "recording", ears: true, mouth: false });
  assert.deepEqual(fromReadBack({ mode: "conversation" }), { mode: "conversation", ears: true, mouth: true });
  assert.deepEqual(fromReadBack({ mode: "conversation", ears: false, mouth: false }), { mode: "conversation", ears: false, mouth: false },
    "a timed ears-off stays what the gateway reports");
  assert.deepEqual(fromReadBack({}), { mode: null, ears: null, mouth: null });
  assert.deepEqual(fromReadBack(null), { mode: null, ears: null, mouth: null });
  assert.equal(labelOf("nope"), "unknown");
});
