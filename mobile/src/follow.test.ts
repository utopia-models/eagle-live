import test from "node:test";
import assert from "node:assert/strict";
import { command, follow } from "./follow.ts";

const L = ["Hi, I saw your post about source code retrieval.", "I built a working demo for it already.", "It pulls every file from the repo and lists them.", "Here is how it looks on screen."];
test("moves to the line he is saying", () => { assert.equal(follow("I built a working demo", L, 0), 1); });
test("finishing a line moves to the next", () => { assert.equal(follow("source code retrieval", L, 0), 1); });
test("never goes backwards", () => { assert.equal(follow("hi I saw your post", L, 2), 2); });
test("does not jump on noise", () => { assert.equal(follow("the the", L, 1), 1); });
test("commands are whole utterances", () => {
  assert.equal(command("Start"), "start"); assert.equal(command("stop recording"), "stop");
  assert.equal(command("I will start the demo now"), null);
});
