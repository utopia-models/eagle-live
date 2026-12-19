import { test } from "node:test";
import assert from "node:assert/strict";
import { decide, applyOnResume, classify, CHECK_EVERY_MS, APPLY_AFTER_AWAY_MS } from "./updatePolicy.ts";

test("checks at most every 6 h", () => {
  const now = 10 * CHECK_EVERY_MS;
  assert.equal(decide(0, now, "wifi"), "download");
  assert.equal(decide(now - 1000, now, "wifi"), "skip");
  assert.equal(decide(now - CHECK_EVERY_MS, now, "wifi"), "download");
});
test("metered or offline never downloads; unknown keeps the pace", () => {
  assert.equal(decide(0, 1e12, "metered"), "skip");
  assert.equal(decide(0, 1e12, "none"), "skip");
  assert.equal(decide(0, 1e12, "unknown"), "download");
  assert.equal(decide(1e12 - 1000, 1e12, "unknown"), "skip");
});
test("classify: wifi/ethernet unmetered, cellular/expensive metered, vpn only when unmetered", () => {
  assert.equal(classify("wifi", false), "wifi");
  assert.equal(classify("wifi", true), "metered");
  assert.equal(classify("ethernet", undefined), "wifi");
  assert.equal(classify("cellular", false), "metered");
  assert.equal(classify("none", false), "none");
  assert.equal(classify("vpn", false), "wifi");
  assert.equal(classify("vpn", undefined), "metered");
  assert.equal(classify("other", false), "metered");
});
test("a fetched update applies only after 5+ min away", () => {
  assert.equal(applyOnResume(true, APPLY_AFTER_AWAY_MS), true);
  assert.equal(applyOnResume(true, APPLY_AFTER_AWAY_MS - 1), false);
  assert.equal(applyOnResume(false, 1e9), false);
});
