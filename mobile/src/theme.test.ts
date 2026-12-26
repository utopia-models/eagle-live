import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync, statSync } from "node:fs";
import { createRequire } from "node:module";
import theme from "./theme.json" with { type: "json" };

const require = createRequire(import.meta.url);
type RGBA = [number, number, number, number];
const parse = (c: string): RGBA => {
  const m = c.match(/^#([0-9a-f]{6})$/i);
  if (m) return [parseInt(m[1].slice(0, 2), 16), parseInt(m[1].slice(2, 4), 16), parseInt(m[1].slice(4), 16), 1];
  const r = c.match(/^rgba\((\d+),\s*(\d+),\s*(\d+),\s*([\d.]+)\)$/);
  if (!r) throw new Error("unparsed colour " + c);
  return [+r[1], +r[2], +r[3], +r[4]];
};
const over = (top: RGBA, bottom: RGBA): RGBA => [0, 1, 2].map(i => Math.round(top[i] * top[3] + bottom[i] * (1 - top[3]))).concat(1) as RGBA;
const lum = ([r, g, b]: RGBA) => { const f = (v: number) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; }; return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
const contrast = (a: RGBA, b: RGBA) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };
const bg = parse(theme.background), card = over(parse(theme.card), bg);

test("text is readable on the dark background and on a glass card (WCAG AA 4.5)", () => {
  for (const [name, fg] of [["foreground", theme.foreground], ["mutedForeground", theme.mutedForeground], ["primary", theme.primary], ["destructive", theme.destructive], ["success", theme.success]] as const) {
    assert.ok(contrast(parse(fg), bg) >= 4.5, `${name} on background: ${contrast(parse(fg), bg).toFixed(2)}`);
    assert.ok(contrast(parse(fg), card) >= 4.5, `${name} on card: ${contrast(parse(fg), card).toFixed(2)}`);
  }
});
test("the accent button text is readable on the accent (AA)", () => {
  assert.ok(contrast(parse(theme.primaryForeground), parse(theme.primary)) >= 4.5);
});
test("the accent capsule is the family pale gold with ink #141416, never white; the grey button is sand with light text", () => {
  // blueBottom: bronze #7D7352 gives ink only 3.90:1 (fails AA 4.5), so both stops are pale gold #EBE2C2 (14.18:1)
  assert.equal(theme.blueTop, "#EBE2C2"); assert.equal(theme.blueBottom, "#EBE2C2"); assert.equal(theme.greyTop, "#2a2a28"); assert.equal(theme.greyBottom, "#222221");
  assert.equal(theme.primaryForeground, "#141416");
  for (const c of [theme.blueTop, theme.blueBottom]) {
    assert.ok(contrast(parse(theme.primaryForeground), parse(c)) >= 4.5, "dark ink on " + c);
    assert.ok(contrast([255, 255, 255, 1], parse(c)) < 4.5, "white text would fail on " + c + ": keep primaryForeground");
  }
  for (const c of [theme.greyTop, theme.greyBottom]) assert.ok(contrast([255, 255, 255, 1], parse(c)) >= 4.5, "white on " + c);
});
test("family dark roles (brand eagle-tokens.css [data-theme=\"dark\"]: sand, pale gold, jade, ruby)", () => {
  assert.equal(theme.background, "#0E0E10"); assert.equal(theme.panel, "#191918"); assert.equal(theme.foreground, "#EDEBE6");
  assert.equal(theme.card, "rgba(246,246,245,0.075)"); assert.equal(theme.muted, "rgba(255,250,237,0.176)");   // sandA 3, sandA 6
  assert.equal(theme.border, "rgba(255,251,237,0.235)"); assert.equal(theme.ring, "rgba(255,249,235,0.341)");   // sandA 7, sandA 8
  assert.equal(theme.mutedForeground, "#b5b3ad"); assert.equal(theme.faint, "#b5b3ad");
  assert.equal(theme.primary, "#EBE2C2"); assert.equal(theme.primaryForeground, "#141416");
  assert.equal(theme.success, "#1fd8a4"); assert.equal(theme.destructive, "#ff949d");
});
test("the accent is the family pale gold (no cyan) and the background is dark", () => {
  const [r, , b] = parse(theme.primary); assert.ok(r > b, "warm, not blue-green");
  assert.ok(lum(bg) < 0.02, "dark");
});
test("tailwind.config.js takes every colour from theme.json", () => {
  const c = require("../tailwind.config.js").theme.extend.colors;
  assert.equal(c.background, theme.background); assert.equal(c.primary.DEFAULT, theme.primary); assert.equal(c.card, theme.card); assert.equal(c.muted.foreground, theme.mutedForeground);
});
test("no old palette (Clear sky slate + cyan, the old gold, the old Cluely blue) left in the source", () => {
  const clearSky = ["#00a2c7", "#23afd0", "#111113", "#4ccce6", "#11809c", "#12677e", "#18191b", "#edeef0", "#b0b4ba", "#2e3135", "#272a2d", "17,17,19", "217,237,255"];
  const old = [...clearSky, "#71d083", "#ff9592", "#81b6ff", "#0544a9", "#022c70", "#18171c", "#1f1e25", "#031a45", "#0c44a1", "207,226,255", "#0a0e16", "#e8edf6", "#9fabc0", "#6f7b91", "#5b9bff", "#06101f", "#ff5c6c", "#ffc53d", "#111110", "#eeeeec", "255,197,61", "#e5484d", "#30a46c"];
  const walk = (d: string): string[] => readdirSync(d).flatMap(f => { const p = d + "/" + f; return statSync(p).isDirectory() ? walk(p) : /\.(tsx?|js|json)$/.test(f) && !f.endsWith(".test.ts") ? [p] : []; });
  const files = [...walk("src"), "tailwind.config.js", "app.config.ts", "global.css"].filter(f => { try { statSync(f); return true; } catch { return false; } });
  for (const f of files) { const t = readFileSync(f, "utf8").toLowerCase(); for (const o of old) assert.ok(!t.includes(o.toLowerCase()), `${f} still has ${o}`); }
});
