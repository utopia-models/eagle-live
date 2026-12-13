// The prompter header's two links, one schema for every video type (Tyler 12-13, "standardize everything"):
//   "Live demo"     = meta.demo_url            (absent for a teardown of an outside company)
//   "System design" = meta.system_design_url   (the hosted tyleryouk.com/for/<tag>/system-design/ page)
// Old producers: meta.diagram_url (hosted) then meta.diagram (a path the server serves, e.g. /ui/dia-<slug>.png, resolved against the server base), then the teardown id convention.
export type ItemLinks = { systemDesign: string; demo: string; universe: boolean };
export const UNIVERSE = "Universe", UNIVERSE_URL = "https://universe.utopiamodels.ai";
export const LIVE_DEMO = "Live demo", SYSTEM_DESIGN = "System design";
const https = (u: unknown) => (typeof u === "string" && /^https?:\/\//i.test(u.trim()) ? u.trim() : "");
export function itemLinks(id: string, meta: any, base: string): ItemLinks {
  const m = meta || {}, root = (base || "").replace(/\/+$/, "");
  const rel = typeof m.diagram === "string" && m.diagram.trim() ? m.diagram.trim() : "";
  const slug = /^universe:teardown-\d+-(.+)$/.exec(id || "");
  const systemDesign = https(m.system_design_url) || https(m.diagram_url) || https(rel) || (rel && root ? root + (rel.startsWith("/") ? "" : "/") + rel : "") || (slug && root ? `${root}/ui/dia-${slug[1]}.png` : "");
  const demo = https(m.demo_url) || https(m.demo);
  const str = (x: unknown) => (typeof x === "string" ? x : ""), src = str(m.source).toLowerCase();
  const universe = /^universe:/.test(id || "") || m.touch === "universe" || src.startsWith("universe") || src.startsWith("teardown");
  return { systemDesign, demo, universe };
}
