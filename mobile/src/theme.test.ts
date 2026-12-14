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
test("the accent capsule is Clear sky cyan with dark ink, never white; the grey button is slate with light text", () => {
  assert.equal(theme.blueTop, "#23afd0"); assert.equal(theme.blueBottom, "#00a2c7"); assert.equal(theme.greyTop, "#2e3135"); assert.equal(theme.greyBottom, "#272a2d");
  for (const c of [theme.blueTop, theme.blueBottom]) {
    assert.ok(contrast(parse(theme.primaryForeground), parse(c)) >= 4.5, "dark ink on " + c);
    assert.ok(contrast([255, 255, 255, 1], parse(c)) < 4.5, "white text would fail on " + c + ": keep primaryForeground");
  }
  for (const c of [theme.greyTop, theme.greyBottom]) assert.ok(contrast([255, 255, 255, 1], parse(c)) >= 4.5, "white on " + c);
});
test("Clear sky roles (brand eagle-tokens.css, Radix slate + cyan dark)", () => {
  assert.equal(theme.background, "#111113"); assert.equal(theme.panel, "#18191b"); assert.equal(theme.foreground, "#edeef0");
  assert.equal(theme.mutedForeground, "#b0b4ba"); assert.equal(theme.primary, "#00a2c7"); assert.equal(theme.primaryForeground, "#111113");
  assert.equal(theme.success, "#1fd8a4"); assert.equal(theme.destructive, "#ff949d");   // brand #41: jade + ruby, aligned to the one cyan
});
test("the accent is cyan (no gold) and the background is dark", () => {
  const [r, , b] = parse(theme.primary); assert.ok(b > r + 60, "blue-green dominates, no red/gold");
  assert.ok(lum(bg) < 0.02, "dark");
});
test("tailwind.config.js takes every colour from theme.json", () => {
  const c = require("../tailwind.config.js").theme.extend.colors;
  assert.equal(c.background, theme.background); assert.equal(c.primary.DEFAULT, theme.primary); assert.equal(c.card, theme.card); assert.equal(c.muted.foreground, theme.mutedForeground);
});
test("no gold, sand or the old Cluely blue left in the source", () => {
  const old = ["#71d083", "#ff9592", "#81b6ff", "#0544a9", "#022c70", "#18171c", "#1f1e25", "#031a45", "#0c44a1", "207,226,255", "#0a0e16", "#e8edf6", "#9fabc0", "#6f7b91", "#5b9bff", "#06101f", "#ff5c6c", "#ffc53d", "#111110", "#eeeeec", "#222221", "#2a2a28", "#b5b3ad", "#3b3a37", "#6f6d66", "#31312e", "255,197,61", "#e5484d", "#30a46c"];
  const walk = (d: string): string[] => readdirSync(d).flatMap(f => { const p = d + "/" + f; return statSync(p).isDirectory() ? walk(p) : /\.(tsx?|js|json)$/.test(f) && !f.endsWith(".test.ts") ? [p] : []; });
  const files = [...walk("src"), "tailwind.config.js", "app.config.ts", "global.css"].filter(f => { try { statSync(f); return true; } catch { return false; } });
  for (const f of files) { const t = readFileSync(f, "utf8").toLowerCase(); for (const o of old) assert.ok(!t.includes(o.toLowerCase()), `${f} still has ${o}`); }
});
