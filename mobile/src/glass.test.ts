import test from "node:test";
import assert from "node:assert/strict";
import { fadeOf } from "./lib/glass";
test("fadeOf: newest is full, each older step fades, never below 0.2", () => {
  assert.equal(fadeOf(0, 4), 1);
  assert.ok(fadeOf(1, 4) < 1 && fadeOf(2, 4) < fadeOf(1, 4) && fadeOf(3, 4) < fadeOf(2, 4));
  assert.ok(Math.abs(fadeOf(4, 4) - 0.2) < 1e-9); assert.ok(Math.abs(fadeOf(99, 4) - 0.2) < 1e-9);
});
