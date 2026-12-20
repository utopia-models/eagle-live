import { test } from "node:test";
import assert from "node:assert/strict";
import { itemLinks, forPageUrl, LIVE_DEMO, SYSTEM_DESIGN } from "./itemLinks";

const B = "http://srv:18787/";
test("button names are the standard pair", () => { assert.equal(LIVE_DEMO, "Live demo"); assert.equal(SYSTEM_DESIGN, "System design"); });
test("system_design_url wins over the legacy diagram_url and meta.diagram", () => {
  assert.equal(itemLinks("x", { system_design_url: "https://s.example/sd/", diagram_url: "https://d.example/a", diagram: "/ui/dia-a.png" }, B).systemDesign, "https://s.example/sd/");
});
test("diagram_url (hosted page) is the fallback", () => {
  assert.equal(itemLinks("x", { diagram_url: "https://d.example/a/" }, B).systemDesign, "https://d.example/a/");
  assert.equal(itemLinks("x", { diagram_url: "https://d.example/a/", diagram: "/ui/dia-a.png" }, B).systemDesign, "https://d.example/a/");
});
test("an image or a server path is never the system design link", () => {
  assert.equal(itemLinks("x", { diagram_url: "https://d.example/a.png", diagram: "/ui/dia-a.png" }, B).systemDesign, "");
  assert.equal(itemLinks("universe:teardown-01-cf", {}, B).systemDesign, "");
  assert.equal(itemLinks("fd-1", {}, B).systemDesign, "");
  assert.equal(itemLinks("x", { diagram: "ui/dia-a.png" }, B).systemDesign, "");
});
test("no stored page: the demo's tag names the hosted system-design page", () => {
  assert.equal(itemLinks("x", { demo_url: "https://demos.tyleryouk.com/acme-1/mvp/" }, B).systemDesign, "https://tyleryouk.com/for/acme-1/system-design/");
});
test("demo_url is the demo link; non-http values are ignored", () => {
  assert.equal(itemLinks("fd-1", { demo_url: "https://demos.tyleryouk.com/1/mvp/" }, B).demo, "https://demos.tyleryouk.com/1/mvp/");
  assert.equal(itemLinks("fd-1", { demo_url: "javascript:x" }, B).demo, "");
  assert.equal(itemLinks("fd-1", undefined, B).demo, "");
});
test("universe flag: id, meta.touch or a universe/teardown source; nothing for others", () => {
  assert.equal(itemLinks("universe:v01", {}, B).universe, true);
  assert.equal(itemLinks("x", { touch: "universe" }, B).universe, true);
  assert.equal(itemLinks("x", { source: "teardown-1212" }, B).universe, true);
  assert.equal(itemLinks("fd-1", { touch: "hunt", source: "hunts" }, B).universe, false);
});
test("Universe link is the module page of the script's set; course versions share one set", async () => {
  const { setOf, universeUrl } = await import("./itemLinks");
  assert.equal(setOf("universe:eagle-course-1-v2-course-intro"), "universe:eagle-course-1");
  assert.equal(setOf("universe:eagle-course-1-what-eagle-eye-does"), "universe:eagle-course-1");
  assert.equal(setOf("universe:eagle-course-s01-pick-where-it-runs"), "universe:eagle-course-s01");
  assert.equal(setOf("universe:eagle-course-s02-run-on-your-laptop"), "universe:eagle-course-s02");
  assert.equal(setOf("universe:eagle-course-h01-x"), "universe:eagle-course-h01");
  assert.equal(setOf("universe:teardown-01-cf::A"), "universe:teardown-01-cf");
  assert.equal(universeUrl("universe:eagle-course-1-v2-course-intro"), "https://universe.utopiamodels.ai/module/universe%3Aeagle-course-1");
  assert.equal(itemLinks("universe:eagle-course-1-v2-course-intro", {}, B).universeUrl, "https://universe.utopiamodels.ai/module/universe%3Aeagle-course-1");
  assert.equal(itemLinks("fd-1", {}, B).universeUrl, "");
});
test("FOR page link is the status entry's for_page (resolved by Universe), https only, never read from the item's meta or derived from the id", () => {
  assert.equal(forPageUrl({ for_page: "https://tyleryouk.com/for/cincinnati-childrens" }), "https://tyleryouk.com/for/cincinnati-childrens");
  assert.equal(forPageUrl({}), "");
  assert.equal(forPageUrl(undefined), "");
  assert.equal(forPageUrl({ for_page: "javascript:x" }), "");
  assert.equal("forPage" in itemLinks("universe:lead-x", { for_page: "https://tyleryouk.com/for/x" }, B), false);
});
