// Build app2 flat into ../ui. Steps: (1) extract app.html's <style> and its one inline <script> (the press path, queue, sync and
// panels: one source until app.html is deleted in phase 5); (2) vite build; (3) copy the four fixed-name files into app/ui.
// Never empties app/ui. `--check` builds to a scratch dir and fails if the committed files differ.
import { readFileSync, writeFileSync, mkdirSync, copyFileSync, existsSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import path from "node:path";
import { fileURLToPath } from "node:url";

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const ui = path.resolve(web, "..", "ui");
const html = readFileSync(path.join(ui, "app.html"), "utf8");
const style = html.match(/<style>([\s\S]*?)<\/style>/);
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
if (!style || scripts.length !== 1) throw new Error(`app.html: expected one <style> and one inline <script>, got ${scripts.length} scripts`);
mkdirSync(path.join(web, "src", "generated"), { recursive: true });
mkdirSync(path.join(web, "public"), { recursive: true });
writeFileSync(path.join(web, "src", "generated", "legacy.css"), "/* generated from app/ui/app.html by scripts/build.mjs; do not edit */\n" + style[1]);
writeFileSync(path.join(web, "public", "app2core.js"), "// generated from app/ui/app.html's inline script by app/web/scripts/build.mjs; do not edit\n" + scripts[0][1]);
const vite = path.join(web, "node_modules", "vite", "bin", "vite.js");
execFileSync(process.execPath, [vite, "build"], { cwd: web, stdio: "inherit" });
const out = ["app2.html", "app2.js", "app2.css", "app2core.js"];
const check = process.argv.includes("--check");
let drift = [];
for (const f of out) {
  const src = path.join(web, "dist", f);
  if (!existsSync(src)) { if (f === "app2.css") continue; throw new Error("missing build output " + f); }
  const dst = path.join(ui, f);
  if (check) { if (!existsSync(dst) || readFileSync(dst, "utf8") !== readFileSync(src, "utf8")) drift.push(f); }
  else copyFileSync(src, dst);
}
const gz = f => existsSync(path.join(web, "dist", f)) ? readFileSync(path.join(web, "dist", f)).length : 0;
console.log("built", out.map(f => f + " " + gz(f) + " B").join(" · "), "sha", createHash("sha256").update(readFileSync(path.join(web, "dist", "app2.js"))).digest("hex").slice(0, 12));
if (drift.length) { console.error("committed app/ui files differ from a fresh build:", drift.join(", ")); process.exit(1); }
