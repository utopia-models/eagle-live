import { test } from "node:test";
import assert from "node:assert/strict";
import { needsFullPull } from "./pullGuard.ts";

test("a full answer or a first pull never repeats", () => {
  assert.equal(needsFullPull(-1, { rev: 5, order: ["a"], items: [] }, []), false);
  assert.equal(needsFullPull(3, { rev: 5, full: true, order: ["a"], items: [{ id: "a", view: {} }] }, []), false);
});
test("a server rev behind the phone's means the counter reset: pull everything", () => {
  assert.equal(needsFullPull(40000, { rev: 31665, full: false, order: ["a"], items: [] }, ["a"]), true);
});
test("an ordered script the phone lacks and the delta did not bring: pull everything", () => {
  assert.equal(needsFullPull(31665, { rev: 31665, full: false, order: ["universe:reel"], items: [] }, ["old"]), true);
});
test("an in-sync delta stays a delta", () => {
  assert.equal(needsFullPull(31000, { rev: 31665, full: false, order: ["a"], items: [{ id: "a", view: {} }] }, []), false);
  assert.equal(needsFullPull(31665, { rev: 31665, full: false, order: ["a"], items: [] }, ["a"]), false);
});
