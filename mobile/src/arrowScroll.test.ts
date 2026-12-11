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
