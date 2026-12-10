import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { normalizeServer, parsePairLink, resolveBases } from "./server.ts";

test("a server URL is normalized to scheme://host[:port][/prefix]", () => {
  assert.equal(normalizeServer("https://vizier.example.com/"), "https://vizier.example.com");
  assert.equal(normalizeServer("  vizier.example.com  "), "https://vizier.example.com");
  assert.equal(normalizeServer("HTTP://192.168.1.20:8798/"), "http://192.168.1.20:8798");
  assert.equal(normalizeServer("https://host.example/vizier/?x=1"), "https://host.example/vizier");
  assert.equal(normalizeServer("http://[::1]:8798"), "http://[::1]:8798");
});
test("anything that is not an http(s) server is refused", () => {
  for (const bad of ["", "   ", "ftp://x.example", "javascript:alert(1)", "https://", "https://a b.example", "https://user@host.example", null, undefined, 42])
    assert.equal(normalizeServer(bad as any), "", String(bad));
});
test("a pairing link carries the server and/or the listening token", () => {
  const tok = "p".repeat(20); // a dummy, not a credential
  assert.deepEqual(parsePairLink("vizier://pair?server=https%3A%2F%2Fviz.example.com%2F&t=" + tok), { server: "https://viz.example.com", token: tok });
  assert.deepEqual(parsePairLink("?pair=" + tok), { token: tok });
  assert.deepEqual(parsePairLink("vizier://pair?s=http://10.0.0.5:8798"), { server: "http://10.0.0.5:8798" });
  assert.deepEqual(parsePairLink("vizier://pair?server=ftp://nope&t=short"), {});
  assert.deepEqual(parsePairLink(null), {});
});
test("standalone default: no server at all", () => {
  assert.deepEqual(resolveBases({}), { primary: "", fallback: "" });
  assert.deepEqual(resolveBases({ stored: "", buildApi: "", buildFallback: "" }), { primary: "", fallback: "" });
});
test("the web build always talks to its own origin (the laptop window)", () => {
  assert.deepEqual(resolveBases({ web: "http://127.0.0.1:18787", stored: "https://other.example", buildApi: "https://x.example" }), { primary: "http://127.0.0.1:18787", fallback: "" });
});
test("the server set at runtime wins over a tenant's build-time default, and gets no fallback", () => {
  assert.deepEqual(resolveBases({ stored: "https://mine.example/", buildApi: "http://10.1.1.1:8798", buildFallback: "https://tenant.example" }), { primary: "https://mine.example", fallback: "" });
});
test("a tenant build (connector pack) keeps its default and fallback route", () => {
  assert.deepEqual(resolveBases({ buildApi: "http://10.1.1.1:8798", buildFallback: "https://tenant.example" }), { primary: "http://10.1.1.1:8798", fallback: "https://tenant.example" });
  assert.deepEqual(resolveBases({ buildFallback: "https://tenant.example" }), { primary: "https://tenant.example", fallback: "" });
  assert.deepEqual(resolveBases({ buildApi: "https://t.example", buildFallback: "https://t.example/" }), { primary: "https://t.example", fallback: "" });
});
test("the shipped app config names no server, no fleet host and no fleet token (UTO-12644)", () => {
  const cfg = readFileSync(new URL("../app.config.ts", import.meta.url), "utf8");
  const plugin = readFileSync(new URL("../plugins/withTailnetCleartext.js", import.meta.url), "utf8");
  for (const f of [cfg, plugin]) {
    assert.ok(!/utopiamodels\.ai/.test(f), "a utopiamodels.ai host is baked in");
    assert.ok(!/\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b/.test(f), "an IP address is baked in");
  }
  assert.match(cfg, /api: process\.env\.VIZIER_API_URL \|\| ""/);
  assert.match(cfg, /fallback: process\.env\.VIZIER_FALLBACK_URL \|\| ""/);
});
