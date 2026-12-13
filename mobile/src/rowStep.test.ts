import { test } from "node:test";
import assert from "node:assert/strict";
import { rowStep } from "./arrowScrollKeys";

test("Session log: Up / Down scroll the page until a row is picked, and again past either end", () => {
  assert.equal(rowStep(-1, 1, 5), null);   // nothing selected: scroll
  assert.equal(rowStep(-1, -1, 5), null);
  assert.equal(rowStep(0, -1, 5), null);   // Up from the first row: back to scrolling up to the card and run-of-show
  assert.equal(rowStep(4, 1, 5), null);    // Down from the last row: scroll
  assert.equal(rowStep(2, 1, 5), 3);
  assert.equal(rowStep(2, -1, 5), 1);
  assert.equal(rowStep(0, 1, 0), null);    // empty log
});
