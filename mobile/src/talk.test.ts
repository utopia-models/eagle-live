import test from "node:test";
import assert from "node:assert/strict";
import { chipOf, speakerLabel } from "./talk.ts";

test("live shows LIVE and only Stop", () => {
  const c = chipOf({ state: "live", venue: "alignerr" });
  assert.equal(c.label, "LIVE"); assert.equal(c.tone, "success"); assert.equal(c.canStop, true); assert.equal(c.canStart, false);
});
test("off allows Start; a forced stop says why", () => {
  assert.deepEqual([chipOf({ state: "off" }).label, chipOf({ state: "off" }).canStart], ["OFF", true]);
  const f = chipOf({ state: "off", forced: "talk to Eagle refused: calendar event 'AI interview: micro1' is on" });
  assert.equal(f.tone, "destructive"); assert.match(f.note, /AI interview: micro1/);
});
test("a refusal carries the server's reason", () => {
  const c = chipOf({ state: "refused", refused: "calendar event 'AI interview: x' is on until 14:15" });
  assert.equal(c.label, "REFUSED"); assert.match(c.note, /until 14:15/); assert.equal(c.canStop, false);
});
test("an unreadable switch is UNKNOWN, never LIVE or OFF; Stop stays available", () => {
  const c = chipOf({ state: "unknown", error: "eagle mode switch unreachable" });
  assert.equal(c.label, "UNKNOWN"); assert.equal(c.canStop, true); assert.equal(c.canStart, false);
  assert.equal(chipOf(null).label, "UNKNOWN");
});
test("transcript sides are YOU and EAGLE", () => { assert.equal(speakerLabel("ME"), "YOU"); assert.equal(speakerLabel("THEM"), "EAGLE"); });
