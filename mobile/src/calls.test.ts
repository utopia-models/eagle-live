import test from "node:test";
import assert from "node:assert/strict";
import { view, cairo24 } from "./callsView.ts";

const base = { active: true, mode: "copilot", title: "Patronus engineering interview", room: { mode: "idle", ears: false, mouth: false, mic_live: false } };

test("open call with live capture shows Listening even when the voice room is idle", () => {
  assert.equal(view({ ...base, capture: { alive: true, hb_age: 0.4 } }, Date.now()).phase, "listening");
});
test("open call with dead capture shows Paused", () => {
  assert.equal(view({ ...base, capture: { alive: false, hb_age: 30 } }, Date.now()).phase, "paused");
});
test("armed but not started shows Ready; no call shows Idle", () => {
  assert.equal(view({ ...base, active: false, armed: { title: "Patronus" } }, Date.now()).phase, "ready");
  assert.equal(view({ ...base, active: false, armed: null }, Date.now()).phase, "idle");
});
test("prep times render in 24-hour Cairo", () => {
  assert.equal(cairo24(new Date("2026-12-19T18:00:00+02:00"), true), "Sat 18:00");
});

test("quiet room with live heartbeats does not raise NO TRANSCRIPT; dead capture does", () => {
  const quiet = view({ ...base, capture: { alive: true, hb_age: 0.5, line_age: 60 } }, Date.now());
  assert.equal(quiet.dead, false);
  const dead = view({ ...base, capture: { alive: false, hb_age: 30, line_age: 60 } }, Date.now());
  assert.equal(dead.dead, true);
});
