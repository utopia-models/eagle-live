import { test } from "node:test";
import assert from "node:assert/strict";
import { cairoClock, cairo24, cairoWhen, cairoDay } from "./time.ts";

// fleet#17412: every time on screen is Cairo time, whatever zone the device runs in (16:00 UTC = 18:00 Cairo in December).
test("Cairo time, not UTC", () => {
  const t = Date.parse("2026-12-19T16:00:00Z") / 1000;
  assert.equal(cairoClock(t), "18:00");
  assert.equal(cairoClock(new Date(t * 1000)), "18:00");
  assert.equal(cairoClock("2026-12-19T16:00:00Z"), "18:00");
  assert.equal(cairo24(new Date(t * 1000), true), "Sat 18:00");
  assert.equal(cairoWhen(t), "Sat 19 Dec, 18:00");
  assert.equal(cairoDay(Date.parse("2026-12-19T22:30:00Z") / 1000), "2026-12-20");   // past midnight in Cairo
});
