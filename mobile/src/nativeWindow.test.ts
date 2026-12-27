// fleet#19180: React Native defines `window` without the DOM's event methods, so `typeof window !== "undefined"` is no guard on Android:
// opening Prep threw and blanked the whole app. Every file that listens on window must ask for the web platform (or be a .web file).
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";

const files = readdirSync("src", { recursive: true }).map(String).filter(f => /\.tsx?$/.test(f) && !/\.(test|web)\.tsx?$/.test(f));

test("no window listener behind a typeof guard alone", () => {
  assert.ok(files.length > 20, "the source files were found");
  for (const f of files) {
    const src = readFileSync(`src/${f}`, "utf8");
    assert.doesNotMatch(src, /if \(typeof window !== "undefined"\) window\.(add|remove)EventListener/, f);
    if (/window\.addEventListener/.test(src)) assert.match(src, /Platform\.OS|isTauri|__TAURI/, `${f}: listens on window with no web or desktop guard`);
  }
});
