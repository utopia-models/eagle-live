import test from "node:test";
import assert from "node:assert/strict";
import { answerText, cardFor, clockLabel, mockQueue, mockSeconds, secondsLeft, dueSummary, countdown, nextTap, NO_PACK_LINE, coverage, drillQueue, grade, host, sourced, web, webSources, type PackFull } from "./prep.ts";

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

test("each question maps to the card of its story", () => {
  const p: PackFull = { venue: "x", title: "X", cards: [{ id: "s1", hook: "H", number: "n", outcome: "o" }], questions: [{ id: "q1", q: "?", story: "s1" }, { id: "q2", q: "?", story: "s9" }] };
  assert.equal(cardFor(p, p.questions![0])?.hook, "H"); assert.equal(cardFor(p, p.questions![1]), undefined);
});
test("drill: a miss comes back first next session, a hit in 3 then 7 then 14 days", () => {
  const D = 86400000, qs = ["a", "b", "c", "d"].map(id => ({ id, q: id }));
  let st = grade({}, "b", false, 0);
  st = grade(st, "c", true, 0);
  assert.equal(st.c.due, 3 * D);
  assert.deepEqual(drillQueue(qs, st, 1000).map(q => q.id), ["b", "a", "d"]);   // miss, new, new; c is not due
  assert.deepEqual(drillQueue(qs, st, 4 * D).map(q => q.id), ["b", "a", "d", "c"]);
  st = grade(st, "c", true, 4 * D); assert.equal(st.c.due, 4 * D + 7 * D);
  st = grade(st, "c", true, 20 * D); assert.equal(st.c.due, 20 * D + 14 * D);
  st = grade(st, "c", true, 40 * D); assert.equal(st.c.step, 2);
  st = grade(st, "c", false, 50 * D); assert.deepEqual(st.c, { due: 50 * D, step: 0, last: "miss" });
});
test("home: due counts new, missed and due hits; parked hits are not due; weak = last miss", () => {
  const D = 86400000, st = { a: { due: 3 * D, step: 0, last: "hit" as const }, b: { due: 0, step: 0, last: "miss" as const } };
  assert.deepEqual(dueSummary(12, st, 1000), { due: 11, weak: 1 });
  assert.deepEqual(dueSummary(12, st, 4 * D), { due: 12, weak: 1 });
  assert.deepEqual(dueSummary(12, {}, 0), { due: 12, weak: 0 });
});

test("a next-interview card with a pack opens it; one without a pack still answers with the no-pack line and files the request once", () => {
  const n = { summary: "Interview: Innovative Solutions phone call", start: "2026-12-10T18:00:00Z", end: "2026-12-10T19:00:00Z", venue: "innovative-solutions" as string | null, minutes_until: 5, live: false };
  assert.deepEqual(nextTap(n), { action: "open", venue: "innovative-solutions" });
  const none = { ...n, venue: null };
  assert.deepEqual(nextTap(none), { action: "details", line: "No prep pack yet; Eagle builds one", file: true });
  assert.equal(NO_PACK_LINE, "No prep pack yet; Eagle builds one");
  assert.equal((nextTap({ ...none, requested: true }) as { file: boolean }).file, false);
});

test("answerText gives the full answer, falls back to the story outcome, else empty", () => {
  const p: PackFull = { venue: "x", title: "X", cards: [{ id: "s1", hook: "H", number: "n", outcome: "the outcome" }] };
  assert.equal(answerText(p, { id: "q1", q: "?", a: "  full words " }), "full words");
  assert.equal(answerText(p, { id: "q2", q: "?", a: "", story: "s1" }), "the outcome");
  assert.equal(answerText(p, { id: "q3", q: "?" }), "");
});

// UTO-19392 (Tyler 12-14, "the exact words I should use, no summary or bullet points"): a quoted spoken paragraph in a brief is a script,
// set large; a bullet or a short quoted line is not.
import { isScript } from "./prep.ts";
test("isScript: a long quoted spoken paragraph is a script, a bullet or a short quote is not", () => {
  const para = '"' + "I'm the founder and lead engineer of Utopia Models and the core of what I've built is a fleet of agents that does real work. ".repeat(2).trim() + '"';
  assert.equal(isScript(para), true);
  assert.equal(isScript("- Situation: a fleet of agents"), false);
  assert.equal(isScript('"Look at the camera."'), false);
});

test("mock run: the pack's ids in its own order, unknown ids skipped, seconds default 90 and clamp to a sane band", () => {
  const p: PackFull = { ...pack, mock: { title: "M", questions: ["q3", "zz9", "q1"] } };
  assert.deepEqual(mockQueue(p).map(q => q.id), ["q3", "q1"]);
  assert.equal(mockSeconds(p), 90);
  assert.equal(mockSeconds({ ...p, mock: { ...p.mock!, seconds: 60 } }), 60);
  assert.equal(mockSeconds({ ...p, mock: { ...p.mock!, seconds: 5 } }), 10);
  assert.equal(mockSeconds({ ...p, mock: { ...p.mock!, seconds: 600 } }), 300);
  assert.deepEqual(mockQueue(pack), []);
});
test("answer clock counts down from the limit and stops at 0", () => {
  assert.equal(secondsLeft(90, 1000, 1000), 90); assert.equal(secondsLeft(90, 1000, 31999), 60); assert.equal(secondsLeft(90, 0, 200000), 0);
  assert.equal(clockLabel(90), "1:30"); assert.equal(clockLabel(5), "0:05");
});

import { whoLine, showDrill, showStartMock } from "./prep.ts";
test("who is asking: the pack's own line, else company from the title plus the interviewer type", () => {
  assert.equal(whoLine({ venue: "t", title: "Terac: US Software Engineers", interview: { role: "Paid interview on AI coding tools" } }), "Asked by Terac. Paid interview on AI coding tools.");
  assert.equal(whoLine({ venue: "t", title: "X", interview: { who: "Terac, a recruiter-led paid interview" } as never }), "Terac, a recruiter-led paid interview");
});
test("Drill and Start mock show only when the pack opts in", () => {
  const base = { venue: "t", title: "T", cards: [{ id: "s1", hook: "h", number: "", outcome: "o" }] };
  assert.equal(showDrill(base), false); assert.equal(showStartMock(base), false);
  assert.equal(showDrill({ ...base, drill: true }), true); assert.equal(showStartMock({ ...base, start_mock: true }), true);
});
