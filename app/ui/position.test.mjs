// "4 of 82": the place among every script not yet sent, and one status word (Tyler 2026-12-07). Pure copy of the header's rule.
import test from "node:test"; import assert from "node:assert/strict";
const pos = (order, rows, cur) => { const ids = order.filter(id => rows.has(id)), at = ids.indexOf(cur); const st = rows.get(cur).state;
  return `${at + 1} of ${ids.length} ${st === "recorded" ? "Recorded" : st === "redo" ? "Redo" : "To record"}`; };
test("position and status", () => {
  const rows = new Map([["a", { state: "ready" }], ["b", { state: "recorded" }], ["c", { state: "redo" }]]);
  assert.equal(pos(["a", "c", "b"], rows, "a"), "1 of 3 To record");
  assert.equal(pos(["a", "c", "b"], rows, "b"), "3 of 3 Recorded");
  rows.set("d", { state: "ready" });   // a new script only grows the total
  assert.equal(pos(["d", "a", "c", "b"], rows, "c"), "3 of 4 Redo");
});
