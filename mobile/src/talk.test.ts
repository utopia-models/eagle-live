import test from "node:test";
import assert from "node:assert/strict";
import { LOCK_MS, MODE_CHOICES, chipOf, speakerLabel, tapAllowed } from "./talk.ts";

test("the three modes carry Tyler's names, in order", () => {
  assert.deepEqual(MODE_CHOICES.map(m => m.name), ["Idle", "Listen only", "Live"]);
  assert.deepEqual(MODE_CHOICES.map(m => m.mode), ["idle", "recording", "conversation"]);
});
test("each server state has its own chip and selects its own control", () => {
  const rows: [any, string, string][] = [[{ state: "off" }, "IDLE", "idle"], [{ state: "listen" }, "LISTEN ONLY", "recording"], [{ state: "live" }, "LIVE", "conversation"]];
  for (const [s, label, sel] of rows) { const c = chipOf(s); assert.equal(c.label, label); assert.equal(c.selected, sel); }
  assert.equal(chipOf({ state: "live" }).tone, "success"); assert.equal(chipOf({ state: "listen" }).tone, "success");
});
test("a forced stop says why and shows Idle", () => {
  const f = chipOf({ state: "off", forced: "talk to Eagle refused: calendar event 'AI interview: micro1' is on" });
  assert.equal(f.tone, "destructive"); assert.equal(f.label, "IDLE"); assert.match(f.note, /AI interview: micro1/);
});
test("a refusal carries the server's reason", () => {
  const c = chipOf({ state: "refused", refused: "calendar event 'AI interview: x' is on until 14:15" });
  assert.equal(c.label, "REFUSED"); assert.match(c.note, /until 14:15/);
});
test("an unreadable switch is UNKNOWN, never LIVE or IDLE", () => {
  assert.equal(chipOf({ state: "unknown", error: "eagle mode switch unreachable" }).label, "UNKNOWN");
  assert.equal(chipOf(null).label, "UNKNOWN"); assert.equal(chipOf(null).selected, null);
});
test("a tap right after a change is ignored (the double-tap that flipped the room back within a second)", () => {
  assert.equal(tapAllowed(1000, 1000 + LOCK_MS), false);
  assert.equal(tapAllowed(1000 + LOCK_MS - 1, 1000 + LOCK_MS), false);
  assert.equal(tapAllowed(1000 + LOCK_MS, 1000 + LOCK_MS), true);
});
test("transcript sides are YOU and EAGLE", () => { assert.equal(speakerLabel("ME"), "YOU"); assert.equal(speakerLabel("THEM"), "EAGLE"); });
