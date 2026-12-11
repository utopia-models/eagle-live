// The shell's one scroll rule (UTO-14084): every tab scrolls on Up/Down, and a screen that owns the arrows keeps them.
import { test } from "node:test";
import assert from "node:assert/strict";
import { STEP, clampScroll, installStep, keyDelta, pickScroller } from "./panelScroll";

test("arrows and page keys scroll; chords and typing do not", () => {
  assert.equal(keyDelta("ArrowDown"), STEP);
  assert.equal(keyDelta("ArrowUp"), -STEP);
  assert.equal(keyDelta("PageDown"), STEP * 5);
  assert.equal(keyDelta("PageUp"), -STEP * 5);
  assert.equal(keyDelta("ArrowDown", { alt: true }), 0);
  assert.equal(keyDelta("ArrowDown", {}, true), 0);
  assert.equal(keyDelta("a"), 0);
});

test("the scroll stays inside the content", () => {
  assert.equal(clampScroll(0, -72, 1000, 400), 0);
  assert.equal(clampScroll(550, 72, 1000, 400), 600);
  assert.equal(clampScroll(100, 72, 1000, 400), 172);
  assert.equal(clampScroll(0, 72, 300, 400), 0);
});

test("the scroller is the widest element that overflows and scrolls", () => {
  const b = (o: Partial<{ scrollTop: number; scrollHeight: number; clientHeight: number; clientWidth: number; overflowY: string }>) => ({ scrollTop: 0, scrollHeight: 400, clientHeight: 400, clientWidth: 600, overflowY: "visible", ...o });
  assert.equal(pickScroller([b({ overflowY: "hidden", scrollHeight: 2000 }), b({ overflowY: "auto", scrollHeight: 2000 })]), 1);
  assert.equal(pickScroller([b({ overflowY: "auto", scrollHeight: 2000, clientWidth: 200 }), b({ overflowY: "scroll", scrollHeight: 900, clientWidth: 580 })]), 1);
  assert.equal(pickScroller([b({ overflowY: "auto" })]), -1);   // fits: nothing to scroll
  assert.equal(pickScroller([]), -1);
});

test("the shell's vizierStep scrolls the panel, and never replaces a screen's own", () => {
  const got: number[] = [];
  const w: any = {};
  const undo = installStep(w, dy => got.push(dy));
  w.vizierStep(1); w.vizierStep(-1);
  assert.deepEqual(got, [STEP, -STEP]);
  undo(); assert.equal(w.vizierStep, undefined);
  const mine = (d: number) => got.push(d * 1000);
  w.vizierStep = mine;
  installStep(w, dy => got.push(dy))();
  assert.equal(w.vizierStep, mine);   // the Prompter keeps its line stepping
  const again = installStep({ vizierStep: Object.assign(() => {}, { shell: true }) } as any, dy => got.push(dy));
  assert.equal(typeof again, "function");
});
