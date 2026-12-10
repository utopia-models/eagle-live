import test from "node:test";
import assert from "node:assert/strict";
import { rectsOf, sameRects } from "./hit";
const el = (left: number, top: number, width: number, height: number) => ({ getBoundingClientRect: () => ({ left, top, width, height }) });
test("rectsOf keeps real boxes, rounds them, drops hidden and tiny ones", () => {
  assert.deepEqual(rectsOf([el(10.4, 5.6, 100.2, 30), el(0, 0, 0, 0), el(1, 1, 3, 3)]), [{ x: 10, y: 6, w: 100, h: 30 }]);
});
test("sameRects compares by value", () => {
  assert.ok(sameRects([{ x: 1, y: 2, w: 3, h: 4 }], [{ x: 1, y: 2, w: 3, h: 4 }]));
  assert.ok(!sameRects([{ x: 1, y: 2, w: 3, h: 4 }], [{ x: 1, y: 2, w: 3, h: 5 }]));
});
