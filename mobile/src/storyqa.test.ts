import test from "node:test";
import assert from "node:assert/strict";
import { storyQA, type PackFull } from "./prep.ts";

// ask 10332: a story card is a real question then the real answer, word for word.
test("storyQA gives the first question told with the story that has a full answer, verbatim", () => {
  const p: PackFull = {
    venue: "x", title: "X", cards: [{ id: "s1", hook: "H", number: "n", outcome: "o" }, { id: "s2", hook: "J", number: "n", outcome: "o" }],
    questions: [{ id: "q1", q: "No answer yet?", story: "s1", a: "  " }, { id: "q2", q: "Tell me about a cache.", story: "s1", a: " I rebuilt it. " }, { id: "q3", q: "Other?", story: "s9", a: "x" }],
  };
  const qa = storyQA(p, p.cards![0]);
  assert.equal(qa?.q.q, "Tell me about a cache."); assert.equal(qa?.a, "I rebuilt it.");
  assert.equal(storyQA(p, p.cards![1]), undefined);
});
