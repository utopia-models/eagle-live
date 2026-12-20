import test from "node:test";
import assert from "node:assert/strict";
import { CHIPS, STATUSES, applyStatus, splitQueue, chipOf, chipText, emptyDrawer, findingLine, isDrawerKey, isOpen, mmss, setOpen } from "./videoStatus";
import { transportKey } from "./transport";
import { keyAction } from "./prompterKeys";

test("every status has its own shape and its own word", () => {
  assert.equal(new Set(STATUSES.map(s => CHIPS[s].glyph)).size, STATUSES.length);
  assert.equal(new Set(STATUSES.map(s => CHIPS[s].label)).size, STATUSES.length);
  assert.equal(chipOf("nonsense").label, "Not recorded");
});
test("a final cut says its length; the others say the word", () => {
  assert.equal(chipText({ status: "ready", length_s: 75.7 }), "Ready 1:16");
  assert.equal(chipText({ status: "uploading" }), "Recorded · uploading");
  assert.equal(chipText({ status: "in_review" }), "In Review");
  assert.equal(chipText({ status: "stopped", line: 10, of: 16 }), "Stopped at line 10 of 16");
  assert.equal(chipText({ status: "stopped" }), "Stopped");
  assert.ok(!STATUSES.some(s => /held/i.test(s) || /held/i.test(CHIPS[s].label)), "no status says held");
  assert.equal(mmss(312.5), "5:13");
});
test("a failed status read keeps the chips already held", () => {
  const held = { a: { status: "ready" as const } };
  assert.equal(applyStatus(held, null), held);
  assert.deepEqual(applyStatus(held, { statuses: { b: { status: "sent" } } }), { b: { status: "sent" } });
});
test("T opens the drawer and collides with nothing the prompter uses", () => {
  assert.ok(isDrawerKey("t") && isDrawerKey("T"));
  assert.ok(!isDrawerKey("t", { ctrl: true }) && !isDrawerKey("t", {}, true));
  for (const k of ["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", " ", "[", "]", "+", "=", "-", "_", "m", "M", "Tab"]) assert.ok(!isDrawerKey(k), k);
  for (const k of ["t", "T"]) assert.ok(!transportKey(k) && !keyAction(k));
});
test("the drawer's open state is per script and collapsed by default", () => {
  let d = emptyDrawer();
  assert.ok(!isOpen(d, "a"));
  d = setOpen(d, "a", true);
  assert.ok(isOpen(d, "a") && !isOpen(d, "b"));
  d = setOpen(d, "a", false);
  assert.ok(!isOpen(d, "a"));
});
test("a finding reads as one sentence line", () => {
  assert.equal(findingLine({ n: 2, t: 12, says: "Hi", picture: "the app", matches: false, why: "generic" }), '2 · 0:12 · does not match · says "Hi" · shows the app · generic');
});
test("finished scripts leave the queue and link to Universe; the open script stays", () => {
  const items = [{ id: "a" }, { id: "b" }, { id: "c" }];
  const st: any = { a: { status: "ready", finished: true, url: "u" }, b: { status: "redo" }, c: { status: "sent", finished: true } };
  assert.deepEqual(splitQueue(items, st), { queue: [{ id: "b" }], finished: [{ id: "a" }, { id: "c" }] });
  assert.deepEqual(splitQueue(items, st, "a").queue.map(i => i.id), ["a", "b"]);
});
