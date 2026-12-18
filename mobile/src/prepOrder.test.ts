import { test } from "node:test";
import assert from "node:assert/strict";
import { splitPrep, jumpMatches, type PrepRow } from "./prepOrder";

const now = new Date(2026, 11, 18, 17, 0);
const r = (venue: string, when?: string, mtime?: number): PrepRow => ({ venue, title: venue.toUpperCase(), questions: 3, when, mtime });

test("today and upcoming first (soonest first), past collapsed (newest first)", () => {
  const { upcoming, past } = splitPrep([r("alignerr", "Thu 12-10 13:00 Cairo"), r("terac", "Fri 12-18 20:00 Cairo"), r("arc", "Sat 12-19 09:00 Cairo"), r("braintrust", "Fri 12-11 10:00 Cairo")], now);
  assert.deepEqual(upcoming.map(x => x.venue), ["terac", "arc"]);
  assert.deepEqual(past.map(x => x.venue), ["braintrust", "alignerr"]);
});
test("a pack with no date uses its mtime; none at all counts as current", () => {
  const today = new Date(2026, 11, 18, 9, 0).getTime() / 1000, old = new Date(2026, 11, 1).getTime() / 1000;
  const { upcoming, past } = splitPrep([r("a", undefined, old), r("b", undefined, today), r("c", "Next Terac paid interview")], now);
  assert.deepEqual(past.map(x => x.venue), ["a"]);
  assert.deepEqual(upcoming.map(x => x.venue).sort(), ["b", "c"]);
});
test("jump matches past packs too, by every word", () => {
  const rows = [{ ...r("a-team"), title: "A.Team" }, { ...r("terac"), title: "Terac" }, { ...r("terac-2"), title: "Old Terac" }];
  assert.deepEqual(jumpMatches(rows, "terac").map(x => x.venue), ["terac", "terac-2"]);
  assert.deepEqual(jumpMatches(rows, ""), []);
});
