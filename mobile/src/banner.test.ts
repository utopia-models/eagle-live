// fleet#19180: the NOW / NEXT banner's title wraps on a phone instead of being cut to one line.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

test("the next meeting's title is not cut to one line", () => {
  const line = readFileSync("src/screens/Calendar.tsx", "utf8").split("\n").find(l => l.includes("{next.summary}"));
  assert.ok(line, "banner title line");
  assert.ok(!line.includes("numberOfLines"), line);
});
