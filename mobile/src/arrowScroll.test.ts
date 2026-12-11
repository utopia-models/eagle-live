import { test } from "node:test";
import assert from "node:assert/strict";
import { scrollDelta, STEP } from "./arrowScrollKeys";

test("Up / Down scroll one step, PageUp / PageDown five", () => {
  assert.equal(scrollDelta("ArrowDown"), STEP);
  assert.equal(scrollDelta("ArrowUp"), -STEP);
  assert.equal(scrollDelta("PageDown"), STEP * 5);
  assert.equal(scrollDelta("PageUp"), -STEP * 5);
});

test("other keys and modifier chords are not ours", () => {
  assert.equal(scrollDelta("a"), 0);
  assert.equal(scrollDelta(" "), 0);
  assert.equal(scrollDelta("ArrowLeft"), 0);
  assert.equal(scrollDelta("ArrowDown", { alt: true }), 0);
  assert.equal(scrollDelta("ArrowUp", { ctrl: true, alt: true }), 0);
  assert.equal(scrollDelta("ArrowDown", { meta: true }), 0);
});

import { rowAction, clampRow } from "./arrowScrollKeys";

test("row lists: Up / Down move, Enter opens, Escape closes; chords are not ours", () => {
  assert.deepEqual(rowAction("ArrowDown"), { kind: "move", d: 1 });
  assert.deepEqual(rowAction("ArrowUp"), { kind: "move", d: -1 });
  assert.deepEqual(rowAction("Enter"), { kind: "open" });
  assert.deepEqual(rowAction("Escape"), { kind: "close" });
  assert.equal(rowAction("ArrowDown", { alt: true }), null);
  assert.equal(rowAction("PageDown"), null);
  assert.equal(rowAction("a"), null);
});

test("the selected row stays inside the list", () => {
  assert.equal(clampRow(-1, 1, 5), 0);
  assert.equal(clampRow(0, -1, 5), 0);
  assert.equal(clampRow(4, 1, 5), 4);
  assert.equal(clampRow(2, 1, 5), 3);
  assert.equal(clampRow(-1, 1, 0), -1);
});
