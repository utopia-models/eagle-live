// The prompter header's two links, one schema for every video type (Tyler 12-13, "standardize everything"):
//   "Live demo"     = meta.demo_url            (absent for a teardown of an outside company)
//   "System design" = meta.system_design_url   (the hosted tyleryouk.com/for/<tag>/system-design/ page)
// Old producers: meta.diagram_url (hosted) then meta.diagram (a path the server serves, e.g. /ui/dia-<slug>.png, resolved against the server base), then the teardown id convention.
export type ItemLinks = { systemDesign: string; demo: string; universe: boolean; universeUrl: string };
export const UNIVERSE = "Universe", UNIVERSE_URL = "https://universe.utopiamodels.ai";
export const LIVE_DEMO = "Live demo", SYSTEM_DESIGN = "System design", FOR_PAGE = "FOR page";
// The Universe page of a script is the page of its video SET (Tyler 12-14: "it should go directly to the page associated with the script"; every version of a course module is one set).
// Same derivation as eagle/universe/module_page.py set_of: token as written (1, s01, h01), never "v2" in a name; any other id is its own set.
const COURSE = /^universe:(eagle-course)-([a-z]?\d+)(?:-|$)/;
export function setOf(id: string): string {
  const base = String(id || "").split("::")[0], m = COURSE.exec(base);
  return m ? `universe:${m[1]}-${m[2]}` : base;
}
export const universeUrl = (id: string) => (id ? `${UNIVERSE_URL}/module/${encodeURIComponent(setOf(id))}` : UNIVERSE_URL);
const https = (u: unknown) => (typeof u === "string" && /^https?:\/\//i.test(u.trim()) ? u.trim() : "");
const IMAGE = /\.(png|jpe?g|gif|webp|svg)(\?|#|$)/i;
const TAG = /^https:\/\/(?:tyleryouk\.com\/for|demos\.(?:tyleryouk\.com|utopiamodels\.ai))\/([0-9a-z][0-9a-z-]*)(?:\/|$)/;
// A system design is a HOSTED PAGE, never an image (Tyler 12-13: "no diagram, put a link to it"; a PNG was the rough draft): image URLs and server paths are dropped;
// with no stored page, the demo's tag names the page (tyleryouk.com/for/<tag>/system-design/).
export function itemLinks(id: string, meta: any, base: string): ItemLinks {
  const m = meta || {};
  void base;
  const page = (u: unknown) => { const x = https(u); return x && !IMAGE.test(x) ? x : ""; };
  const demo = https(m.demo_url) || https(m.demo);
  const tag = TAG.exec(demo)?.[1];
  const systemDesign = page(m.system_design_url) || page(m.diagram_url) || (tag ? `https://tyleryouk.com/for/${tag}/system-design/` : "");
  const str = (x: unknown) => (typeof x === "string" ? x : ""), src = str(m.source).toLowerCase();
  const universe = /^universe:/.test(id || "") || m.touch === "universe" || src.startsWith("universe") || src.startsWith("teardown");
  return { systemDesign, demo, universe, universeUrl: universe ? universeUrl(id) : "" };
}
/** "FOR page" link: the page Universe resolved for this script and sent with its status (GET /queue/status -> for_page; Universe finds it from the sites's own FOR pages, never a field on the queue item). */
export const forPageUrl = (e?: { for_page?: unknown } | null) => { const u = https(e?.for_page); return u && !IMAGE.test(u) ? u : ""; };
