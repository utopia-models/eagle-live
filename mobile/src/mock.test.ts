import test from "node:test";
import assert from "node:assert/strict";
import { bandPct, clock, endOfAnswer, nextAsk } from "./mock.ts";

test("the answer ends 2.5 s after he stops, never before he has spoken, and at 90 s regardless", () => {
  assert.equal(endOfAnswer(false, 10, 10), null);   // silence is waited through, not filled
  assert.equal(endOfAnswer(true, 2.4, 20), null);
  assert.equal(endOfAnswer(true, 2.5, 20), "silence");
  assert.equal(endOfAnswer(false, 0, 90), "cap");
});
test("the room asks what the server said next", () => {
  assert.deepEqual(nextAsk({ next: "followup", followup_text: "What did you do?" }), { kind: "followup", text: "What did you do?" });
  assert.deepEqual(nextAsk({ next: "question", question: { id: "q2", q: "Next?" } }), { kind: "question", text: "Next?", qid: "q2" });
  assert.equal(nextAsk({ next: "done" }).kind, "done");
});
test("clock and band", () => { assert.equal(clock(75), "1:15"); assert.equal(clock(5), "0:05"); assert.ok(Math.abs(bandPct().from - 1 / 3) < 1e-9); });
