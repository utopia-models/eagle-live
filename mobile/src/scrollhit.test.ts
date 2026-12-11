// UTO-13693 "I can't scroll on the prep page": on the desktop's click-through window a wheel only reaches the page over a hit
// rect, so every scroll area of Prep (and the Mock and Debrief screens it opens) must be one.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { SCROLL_HIT, SEL } from "./hit";
test("SCROLL_HIT renders data-hit, which the hit-rect selector picks up", () => {
  assert.equal(SCROLL_HIT.dataSet.hit, "1");
  assert.ok(SEL.split(",").includes("[data-hit]"));
});
for (const f of ["Prep", "MockRoom", "Debrief"]) test(`${f}: every ScrollView is a hit rect`, () => {
  const src = readFileSync(new URL(`./screens/${f}.tsx`, import.meta.url), "utf8");
  const opens = src.match(/<ScrollView\b[^>]*/g) ?? [];
  assert.ok(opens.length > 0);
  for (const o of opens) assert.match(o, /SCROLL_HIT/, o);
});
