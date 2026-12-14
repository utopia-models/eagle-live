import test from "node:test";
import assert from "node:assert/strict";
import { analysisView } from "./calls.ts";

test("analysis strip is hidden with no lines or in Listen only", () => {
  assert.equal(analysisView(null), null);
  assert.equal(analysisView({ lines: 0 }), null);
  assert.equal(analysisView({ suppressed: true, lines: 5 }), null);
});
test("analysis strip shows talk share, pace, fillers and the live nudges", () => {
  const v = analysisView({ lines: 4, talk_ratio_me: 0.67, wpm_me: 140, filler_rate: 0.04, questions: { me: 1, them: 2 }, engagement: 55, alerts: [{ code: "talk_ratio", severity: "warn", message: "hand it back" }] })!;
  assert.deepEqual(v.stats[0], ["You talk", "67%"]); assert.deepEqual(v.stats[1], ["Pace", "140 wpm"]); assert.equal(v.alerts[0].message, "hand it back");
});
