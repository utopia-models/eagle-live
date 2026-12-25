import { test } from "node:test";
import assert from "node:assert/strict";
import { initialTab } from "./nav";

const IDS = ["calendar", "calls", "prep", "session", "settings"];   // the Prompter tab moved to Universe (fleet#18802)

test("?tab=session opens the Session tab", () => {
  assert.equal(initialTab("?tab=session", IDS), "session");
  assert.equal(initialTab("?expo=1&tab=Session", IDS), "session");
});
test("no tab or an unknown tab opens the Calendar", () => {
  assert.equal(initialTab("", IDS), "calendar");
  assert.equal(initialTab("?tab=nope", IDS), "calendar");
  assert.equal(initialTab("?xtab=session", IDS), "calendar");
});
test("?tab=prompter no longer opens a tab: it falls back to the Calendar", () => {
  assert.equal(initialTab("?tab=prompter", IDS), "calendar");
});
