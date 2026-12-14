import test from "node:test";
import assert from "node:assert/strict";
import { applyQueue, empty, position, pullPath, target } from "./scriptCache.ts";

const view = (...ls: string[]) => ({ sections: [{ lines: ls.map(text => ({ text })) }] });
const row = (id: string, rv: number, ...ls: string[]) => ({ id, rv, sha: id + rv, title: id, label: "L " + id, view: view(...ls) });

test("a full pull fills the cache and a delta replaces only the item whose rv moved", () => {
  let s = applyQueue(empty(), { full: true, rev: 5, order: ["a", "b", "c"], items: [row("a", 1, "x"), row("b", 2, "y"), row("c", 3, "z")] });
  assert.equal(pullPath(s), "/api/eagle-live/queue?views=1&since=5");
  const b = s.items.b;
  s = applyQueue(s, { full: false, rev: 6, order: ["a", "b", "c"], items: [row("c", 4, "z2")] });
  assert.equal(s.items.b, b); assert.deepEqual(s.items.c.lines, ["z2"]); assert.equal(s.rev, 6);
});
test("a reorder arrives as `order` alone and a script that left the queue leaves the cache", () => {
  let s = applyQueue(empty(), { full: true, rev: 1, order: ["a", "b", "c"], items: [row("a", 1, "x"), row("b", 1, "y"), row("c", 1, "z")] });
  s = applyQueue(s, { full: false, rev: 2, order: ["c", "a"], items: [] });
  assert.deepEqual(s.order, ["c", "a"]); assert.equal(s.items.b, undefined);
});
test("Next, Prev and a pick come from the cache; the ends do not wrap; an unknown id is null", () => {
  const s = applyQueue(empty(), { full: true, rev: 1, order: ["a", "b", "c"], items: [row("a", 1, "x"), row("b", 1, "y"), row("c", 1, "z")] });
  assert.equal(target(s, "a", { step: 1 })?.id, "b");
  assert.equal(target(s, "b", { step: -1 })?.id, "a");
  assert.equal(target(s, "a", { step: -1 }), null);
  assert.equal(target(s, "c", { step: 1 }), null);
  assert.equal(target(s, "a", { id: "c" })?.id, "c");
  assert.equal(target(s, "a", { id: "zz" }), null);
  assert.deepEqual(position(s, "c"), { pos: 2, count: 3 });
});
test("a row with no spoken view is never a toggle target", () => {
  const s = applyQueue(empty(), { full: true, rev: 1, order: ["a", "h"], items: [row("a", 1, "x"), { id: "h", rv: 1, view: null }] });
  assert.deepEqual(s.order, ["a"]);
});
