// The prompter header's links (Tyler 12-13): a script's diagram and demo open in the browser from the header, never as an image under it.
// diagram_url (hosted) wins; else meta.diagram (a path the server serves, e.g. /ui/dia-<slug>.png) resolved against the server base; else the teardown id convention.
export type ItemLinks = { diagram: string; demo: string };
const https = (u: unknown) => (typeof u === "string" && /^https?:\/\//i.test(u.trim()) ? u.trim() : "");
export function itemLinks(id: string, meta: any, base: string): ItemLinks {
  const m = meta || {}, root = (base || "").replace(/\/+$/, "");
  const rel = typeof m.diagram === "string" && m.diagram.trim() ? m.diagram.trim() : "";
  const slug = /^universe:teardown-\d+-(.+)$/.exec(id || "");
  const diagram = https(m.diagram_url) || https(rel) || (rel && root ? root + (rel.startsWith("/") ? "" : "/") + rel : "") || (slug && root ? `${root}/ui/dia-${slug[1]}.png` : "");
  const demo = https(m.demo_url) || https(m.demo);
  return { diagram, demo };
}
