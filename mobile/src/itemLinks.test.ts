import { test } from "node:test";
import assert from "node:assert/strict";
import { itemLinks, LIVE_DEMO, SYSTEM_DESIGN } from "./itemLinks";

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
