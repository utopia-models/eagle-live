// The UI-to-Rust contract and parity: app2's React chrome has every id app.html has, and the globals/ids main.rs calls exist in the core.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { readFileSync } from "node:fs";
import path from "node:path";
import App from "../src/App";

const ui = path.resolve(__dirname, "..", "..", "ui");
const v1 = readFileSync(path.join(ui, "app.html"), "utf8");
const ids = (h: string) => new Set([...h.matchAll(/\sid="([^"]+)"/g)].map(m => m[1]));
const bodyV1 = v1.slice(v1.indexOf("<body>"), v1.indexOf("<script>"));

describe("app2 chrome", () => {
  it("has every element id of app.html", () => {
    const v2 = ids(renderToStaticMarkup(<App />));
    const missing = [...ids(bodyV1)].filter(i => !v2.has(i));
    expect(missing).toEqual([]);
  });
  it("keeps the shortcut legend text the tests and Tyler rely on", () => {
    const h = renderToStaticMarkup(<App />);
    for (const k of ["↑ ↓", "← →", "Tab", "Alt+V"]) expect(h).toContain(k);
    expect(h).toContain("show / hide");
  });
  it("the Rust-called globals are defined by the shared core", () => {
    const core = v1.slice(v1.indexOf("<script>"));
    for (const g of ["eagleLiveStep", "eagleLivePart", "eagleLiveTab", "eagleLivePanels", "eagleLiveSelftest"])
      expect(core, g).toContain("window." + g);
    // the VSL/queue globals, the Top button and the VSLs tab moved to Universe with the prompter (fleet#18802)
    for (const g of ["eagleLiveState", "eagleLiveRecToggle", "eagleLiveQueueLoad", "eagleLiveHandoff"]) expect(core, g).not.toContain("window." + g);
    expect(renderToStaticMarkup(<App />)).not.toContain('id="topbtn"');
    expect(renderToStaticMarkup(<App />)).not.toContain('id="tab-tscript"');
  });
  it("registers no service worker (eagle-live#14)", () => {
    expect(v1).not.toMatch(/serviceWorker\.register/);
  });
});
