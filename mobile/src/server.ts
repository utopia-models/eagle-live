// Which Vizier server the app talks to (UTO-12644). Pure: no React Native imports, so `npm test` runs it under node.
// Default for a standalone install: NO server. The user sets one at runtime on the pairing screen (Settings) or by opening a
// pairing link `vizier://pair?server=<url>&t=<token>` (or `/app/?server=<url>&pair=<token>`), the way a self-hosted
// Supabase client is pointed at its own API URL. A tenant's private connector pack (the Utopia fleet is tenant 1) may bake
// a default and a fallback in at build time through VIZIER_API_URL / VIZIER_FALLBACK_URL; nothing in this repo names a host.

/** A server URL the app will accept: http(s) origin plus an optional path prefix, no query, no trailing slash. "" when empty or invalid. */
export function normalizeServer(raw: unknown): string {
  if (typeof raw !== "string") return "";
  let s = raw.trim();
  if (!s) return "";
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(s)) s = "https://" + s;   // "vizier.example.com" means https
  const m = s.match(/^(https?):\/\/([^/?#\s@]+)(\/[^?#\s]*)?(?:[?#].*)?$/i);
  if (!m) return "";
  const host = m[2].toLowerCase();
  if (!/^(\[[0-9a-f:.]+\]|[a-z0-9.-]+)(:\d{1,5})?$/.test(host)) return "";
  const path = (m[3] || "").replace(/\/+$/, "");
  return `${m[1].toLowerCase()}://${host}${path}`;
}

export type PairLink = { server?: string; token?: string };

/** Reads a pairing link or query string: `server=`/`s=` sets the server, `pair=`/`t=` the listening token. */
export function parsePairLink(url: string | null | undefined): PairLink {
  const out: PairLink = {};
  if (!url) return out;
  const t = url.match(/[?&](?:pair|t)=([A-Za-z0-9_-]{16,})/);
  if (t) out.token = t[1];
  const s = url.match(/[?&](?:server|s)=([^&#]+)/);
  if (s) {
    let v = s[1];
    try { v = decodeURIComponent(v); } catch { /* keep raw */ }
    const n = normalizeServer(v);
    if (n) out.server = n;
  }
  return out;
}

export type Bases = { primary: string; fallback: string };

/**
 * Where calls go. The web build (the laptop window, a browser) is served by the Vizier server itself: same origin, always.
 * On the phone: the server the user set at runtime wins; else the tenant's build-time default; else none (primary "").
 * The fallback (a second route to the same server, e.g. a public origin behind an access proxy) only applies to the
 * build-time default, never to a server the user typed.
 */
export function resolveBases(o: { web?: string; stored?: string; buildApi?: string; buildFallback?: string }): Bases {
  if (o.web) return { primary: o.web, fallback: "" };
  const stored = normalizeServer(o.stored);
  if (stored) return { primary: stored, fallback: "" };
  const api = normalizeServer(o.buildApi);
  const fb = normalizeServer(o.buildFallback);
  if (api) return { primary: api, fallback: fb === api ? "" : fb };
  return { primary: fb, fallback: "" };
}
