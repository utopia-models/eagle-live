import test from "node:test";
import assert from "node:assert/strict";
import { CHECK_EVERY_MS, DEFAULT_FEED, cleartextHost, due, feedDir, isNewer, parseRelease, versionUrl } from "./update";

const SHA = "a".repeat(64);
test("feed URL: a directory or its version.json, both resolve to version.json", () => {
  assert.equal(versionUrl(DEFAULT_FEED), "http://100.71.25.43:8791/updates/vizier/version.json");
  assert.equal(versionUrl("https://x.example/feed"), "https://x.example/feed/version.json");
  assert.equal(versionUrl("https://x.example/feed/version.json"), "https://x.example/feed/version.json");
  assert.equal(feedDir(""), DEFAULT_FEED);
});
test("release: the DPC feed shape, absolute url", () => {
  const r = parseRelease({ packageName: "com.utopia.vizier", versionCode: 29433510, versionName: "1.0.0", url: "http://h/a.apk", sha256: SHA.toUpperCase() }, DEFAULT_FEED);
  assert.deepEqual(r, { versionCode: 29433510, versionName: "1.0.0", url: "http://h/a.apk", sha256: SHA, sha: "" });
});
test("release: relative apk name, or build-apk.sh's name when none is given", () => {
  assert.equal(parseRelease({ versionCode: 5, apk: "vizier-latest.apk", sha256: SHA }, DEFAULT_FEED)!.url, DEFAULT_FEED + "vizier-latest.apk");
  assert.equal(parseRelease({ package: "com.utopia.vizier", version: "1.0.0", versionCode: 7, sha256: SHA, sha: "3db9e2a" }, DEFAULT_FEED)!.url, DEFAULT_FEED + "vizier-1.0.0-7.apk");
});
test("release: refused when it is another app, has no versionCode, or cannot be verified", () => {
  assert.equal(parseRelease({ packageName: "ai.utopiamodels.dpc", versionCode: 9, url: "x.apk", sha256: SHA }, DEFAULT_FEED), null);
  assert.equal(parseRelease({ versionCode: "nope", sha256: SHA }, DEFAULT_FEED), null);
  assert.equal(parseRelease({ versionCode: 9, url: "x.apk" }, DEFAULT_FEED), null);
  assert.equal(parseRelease(null, DEFAULT_FEED), null);
});
test("newer only when the feed's versionCode is strictly higher", () => {
  const r = parseRelease({ versionCode: 10, sha256: SHA }, DEFAULT_FEED);
  assert.equal(isNewer(r, 9), true); assert.equal(isNewer(r, 10), false); assert.equal(isNewer(r, 11), false); assert.equal(isNewer(null, 0), false);
});
test("checks: on launch, then every 6 h", () => {
  assert.equal(CHECK_EVERY_MS, 6 * 3600_000);
  assert.equal(due(0, 1), true); assert.equal(due(1000, 1000 + CHECK_EVERY_MS - 1), false); assert.equal(due(1000, 1000 + CHECK_EVERY_MS), true);
});
test("cleartext host only for an http feed", () => {
  assert.equal(cleartextHost(DEFAULT_FEED), "100.71.25.43"); assert.equal(cleartextHost("https://x.example/f/"), null);
});
