import { test } from "node:test";
import assert from "node:assert/strict";
import { until, who } from "./calendar";

const T = Date.parse("2026-12-13T15:00:00Z");
const at = (min: number) => new Date(T + min * 60000).toISOString();

test("until: minutes, hours, now, ended, beyond a day", () => {
  assert.equal(until(at(4), at(34), T), "in 4 min");
  assert.equal(until(at(0.5), at(30), T), "in 1 min");
  assert.equal(until(at(60), at(90), T), "in 1 h");
  assert.equal(until(at(135), at(165), T), "in 2 h 15 min");
  assert.equal(until(at(-5), at(25), T), "now");
  assert.equal(until(at(-60), at(-30), T), "");
  assert.equal(until(at(25 * 60), at(26 * 60), T), "");
});

test("who: three names then +n, empty for none", () => {
  assert.equal(who(undefined), "");
  assert.equal(who([]), "");
  assert.equal(who(["Dana Lee", "Sam Ortiz"]), "Dana Lee, Sam Ortiz");
  assert.equal(who(["A", "B", "C", "D", "E"]), "A, B, C +2");
});
