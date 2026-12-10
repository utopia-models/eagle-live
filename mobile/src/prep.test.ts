import test from "node:test";
import assert from "node:assert/strict";
import { countdown, coverage, host, sourced, web, webSources, type PackFull } from "./prep.ts";

const pack: PackFull = {
  venue: "x", title: "X", stories: [{ id: "s1", title: "A" }, { id: "s2", title: "B" }, { id: "s3", title: "C" }],
  questions: [{ id: "q1", q: "?", story: "s1" }, { id: "q2", q: "?", story: "s2" }, { id: "q3", q: "?", story: "s1" }, { id: "q4", q: "?", story: "zz" }],
  process: { themes: [{ name: "Own", questions: ["q1", "q3"], source: "https://a.example/x" }, { name: "Debug", questions: ["q2"], source: "/var/tmp/scratch.md" }, { name: "Gap", questions: ["q4"] }] },
  sources: ["https://a.example/x", "/var/tmp/notes.md"],
};

test("coverage maps stories to themes; a theme no known story answers is a gap", () => {
  const c = coverage(pack);
  assert.deepEqual(c.rows.map(r => [r.name, r.stories, r.gap]), [["Own", ["s1"], false], ["Debug", ["s2"], false], ["Gap", [], true]]);
  assert.equal(c.rows[0].questions, 2);
});
test("a source that is not a web link is never shown", () => {
  assert.equal(coverage(pack).rows[1].source, null);
  assert.equal(web("/var/tmp/x"), null); assert.equal(web(undefined), null); assert.equal(web("https://a.b/c"), "https://a.b/c");
  assert.deepEqual(webSources(pack), ["https://a.example/x"]);
  assert.deepEqual(sourced([{ text: "t", source: "https://s" }, { text: "u", source: "" }, { text: "", source: "https://s" }]).map(r => r.text), ["t"]);
});
test("countdown reads in minutes, hours, days", () => {
  assert.equal(countdown(0), "starting now"); assert.equal(countdown(45), "in 45 min"); assert.equal(countdown(125), "in 2 h 5 min");
  assert.equal(countdown(180), "in 3 h"); assert.equal(countdown(60 * 50), "in 2 d 2 h"); assert.equal(countdown(5, true), "in progress");
});
test("host strips scheme and www", () => { assert.equal(host("https://www.glassdoor.com/Interview/x"), "glassdoor.com"); });
