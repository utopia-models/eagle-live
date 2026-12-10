import test from "node:test";
import assert from "node:assert/strict";
import { history, replay, topFillers, verdictRank } from "./debrief.ts";

test("verdict scale orders Strong No Hire below Strong Hire; unknown is -1", () => {
  assert.ok(verdictRank("Lean Hire") > verdictRank("Mixed")); assert.equal(verdictRank("nope"), -1); assert.equal(verdictRank(null), -1);
});
test("history keeps this venue's scored mocks oldest first and reads the trend", () => {
  const rows = [
    { id: "c", venue: "m", mock: true, scored: true, verdict: "Lean Hire", started_at: 3, status: "done" },
    { id: "a", venue: "m", mock: true, scored: true, verdict: "Mixed", started_at: 1, status: "done" },
    { id: "x", venue: "other", mock: true, scored: true, verdict: "Strong Hire", started_at: 2, status: "done" },
    { id: "u", venue: "m", mock: true, scored: false, verdict: null, started_at: 2, status: "done" },
  ];
  const h = history(rows, "m");
  assert.deepEqual(h.runs.map(r => r.id), ["a", "c"]); assert.equal(h.trend, "up");
  assert.equal(history(rows.slice(0, 1), "m").trend, null);
});
test("replay pins a coaching moment to the answer that contains its quote", () => {
  const turns = [{ qid: "q1", kind: "question", asked: "A?", answer: "I moved it to background polling.", seconds: 40 }, { qid: "q1", kind: "followup", asked: "B?", answer: "Not sure.", seconds: 5 }];
  const r = replay(turns, [{ qid: "q1", quote: "I moved it to background polling", fix: "Lead with the result." }]);
  assert.equal(r[0].coaching.length, 1); assert.equal(r[1].coaching.length, 0);
});
test("top fillers", () => { assert.equal(topFillers({ um: 3, uh: 1, like: 5 }, 2), "like x5, um x3"); });
