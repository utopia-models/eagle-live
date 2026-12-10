import test from "node:test";
import assert from "node:assert/strict";
import { clampLine, keyAction, positionBody, shouldSend } from "./prompterKeys.ts";

test("arrows map to line and script steps", () => {
  assert.deepEqual(keyAction("ArrowDown"), { kind: "line", d: 1 });
  assert.deepEqual(keyAction("ArrowUp"), { kind: "line", d: -1 });
  assert.deepEqual(keyAction("ArrowRight"), { kind: "script", d: 1 });
  assert.deepEqual(keyAction("ArrowLeft"), { kind: "script", d: -1 });
});
test("other keys and chords are not ours (no take can start from a key)", () => {
  for (const k of ["a", " ", "Enter", "r", "R", "Escape", "Tab"]) assert.equal(keyAction(k), null);
  assert.equal(keyAction("ArrowDown", { ctrl: true }), null);
  assert.equal(keyAction("ArrowLeft", { alt: true }), null);
});
test("the line never leaves the script", () => {
  assert.equal(clampLine(0, -1, 5), 0);
  assert.equal(clampLine(4, 1, 5), 4);
  assert.equal(clampLine(2, 1, 5), 3);
  assert.equal(clampLine(3, -1, 5), 2);
  assert.equal(clampLine(0, 1, 0), 0);
});
test("the position body is 1-based and carries the line's text", () => {
  assert.deepEqual(positionBody("T", ["a", "b", "c"], 1), { part: 1, parts: 1, title: "T", line: 2, lines: 3, text: "b" });
  assert.equal(positionBody("T", ["a"], 9).line, 1);   // a stale cursor past a shorter script lands on the last line
});
test("a position is sent on a change, re-sent every 5 s, and never for an empty script", () => {
  assert.equal(shouldSend("x", "y", 1000, 1100, 3), true);
  assert.equal(shouldSend("x", "x", 1000, 3000, 3), false);
  assert.equal(shouldSend("x", "x", 1000, 6000, 3), true);
  assert.equal(shouldSend("x", "y", 1000, 1100, 0), false);
  assert.equal(shouldSend("x", "x", 1000, 1100, 3, true), true);
});
