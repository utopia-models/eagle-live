// node --test app/ui/loader-retry.test.mjs
// UTO-14092 (Tyler 12-11: "it consistently says not able to connect to ra server"): the bundled fallback page goes back to the
// loader when the LOADER's origin answers, even when its own SERVER is a different (dead) address.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("./app.html", import.meta.url), "utf8");
const loader = readFileSync(new URL("./index.html", import.meta.url), "utf8");
const block = src.match(/\/\/ <loader-retry>([\s\S]*?)\/\/ <\/loader-retry>/)[1];
const loaderOrigin = new Function(`${block.match(/function loaderOrigin[\s\S]*?\n\}/)[0]}; return loaderOrigin;`)();
const q = s => new URLSearchParams(s);

test("the origin is the loader's own: ?ui, config ui, an https server, then Ra :8448", () => {
  assert.equal(loaderOrigin(q(""), {}, ""), "https://ra.tail4016d7.ts.net:8448");
  assert.equal(loaderOrigin(q(""), { server: "http://127.0.0.1:8786" }, ""), "https://ra.tail4016d7.ts.net:8448");   // an http SERVER is not the UI origin
  assert.equal(loaderOrigin(q(""), { server: "http://100.127.249.81:18787" }, "https://x.example/"), "https://x.example");
  assert.equal(loaderOrigin(q(""), { server: "https://s.example" }, "https://x.example"), "https://s.example");
  assert.equal(loaderOrigin(q(""), { ui: "https://u.example/", server: "https://s.example" }, ""), "https://u.example");
  assert.equal(loaderOrigin(q("?ui=https://q.example"), { ui: "https://u.example" }, ""), "https://q.example");
  assert.ok(loader.includes('"https://ra.tail4016d7.ts.net:8448"'), "index.html still defaults to the same origin");
});

test("the bundled page retries on a timer, only as the bundled copy, never while a take records", () => {
  assert.match(src, /if \(!FROM_SERVER\) setInterval\(loaderRetry, \d+\)/);
  assert.match(block, /FROM_SERVER \|\| !window\.__TAURI__ \|\| CFG\.ui === "bundled" \|\| takeBusy\(health\)/);
  assert.match(block, /if \(h\.ok && h\.ui\) location\.replace\("index\.html" \+ location\.search\)/);
});

test("the loader tries the eagle-host edge first and Ra second, either order, one origin when pinned, Ra alone when the edge is off (12-14)", () => {
  assert.match(loader, /const EDGE = "https:\/\/eagle-host\.tail4016d7\.ts\.net:8449", RA = "https:\/\/ra\.tail4016d7\.ts\.net:8448"/);
  assert.match(loader, /const cands = pick \|\| bundled \|\| edgeOff \? \[lead\] : \[lead, \.\.\.\[EDGE, RA\]\.filter\(o => o !== lead\)\]/);
  assert.match(loader, /localStorage\.getItem\("eagle-live\.edge"\) === "0" \|\| cfg\.edge === false/);
  assert.match(loader, /for \(const o of cands\)/);
  const caps = JSON.parse(readFileSync(new URL("../capabilities/remote.json", import.meta.url), "utf8"));
  assert.ok(caps.remote.urls.includes("https://eagle-host.tail4016d7.ts.net:8449/*"), "the edge origin gets the same window commands (capture exclusion)");
});
