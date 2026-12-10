// Talks to the Vizier server. Which one is set at runtime (Settings, or a pairing link with server=); default none (UTO-12644).
// A tenant build may bake a default server, a fallback route and an access-proxy header pair in through app.config.ts extra.
import Constants from "expo-constants";
import { Platform } from "react-native";
import { getKv, setKv } from "./db";
import { normalizeServer, resolveBases, type Bases } from "./server";

const X = (Constants.expoConfig?.extra ?? {}) as { api?: string; fallback?: string; access?: { id?: string; secret?: string } };
// On the web build (the laptop Tauri window, or a browser) Vizier serves the app itself: same origin, no token.
const WEB = Platform.OS === "web" && typeof window !== "undefined" ? window.location.origin : "";

const KEY = "server_url";
let cached: Bases | null = null;
const listeners = new Set<(b: Bases) => void>();

/** The server this app talks to now ({ primary: "" } when none is set). */
export async function bases(): Promise<Bases> {
  if (cached) return cached;
  const stored = WEB ? "" : await getKv<string>(KEY, "");
  return (cached = resolveBases({ web: WEB, stored, buildApi: X.api, buildFallback: X.fallback }));
}
export const serverBase = async () => (await bases()).primary;
/** Set (or clear, with "") the server at runtime. Returns the normalized URL; throws on an invalid one. */
export async function setServer(raw: string): Promise<string> {
  const n = normalizeServer(raw);
  if (raw.trim() && !n) throw new ApiError(0, "not a server URL: " + raw.trim());
  await setKv(KEY, n);
  cached = null;
  const b = await bases();
  listeners.forEach(f => f(b));
  return n;
}
export function onServerChange(f: (b: Bases) => void) { listeners.add(f); return () => { listeners.delete(f); }; }

// The access-proxy headers (e.g. a Cloudflare Access service token) go only to the build-time fallback route that needs them.
const access = (base: string, b: Bases): Record<string, string> =>
  X.access?.id && X.access?.secret && b.fallback && base === b.fallback ? { "CF-Access-Client-Id": X.access.id, "CF-Access-Client-Secret": X.access.secret } : {};

export class ApiError extends Error { constructor(public status: number, m: string) { super(m); } }

async function one(base: string, b: Bases, path: string, init: RequestInit | undefined, ms: number) {
  let r: Response;
  try { r = await fetch(base + path, { ...init, headers: { accept: "application/json", ...access(base, b), ...(init?.headers ?? {}) }, signal: AbortSignal.timeout(ms) }); }
  catch { throw new ApiError(0, "cannot reach " + base); }
  const body: any = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiError(r.status, body?.error || "HTTP " + r.status);
  return body;
}

/** One call: the server first, the fallback route when the server cannot be reached at all (status 0). Throws ApiError(0) when none answers or none is set. */
export async function call(path: string, init?: RequestInit, ms = 8000): Promise<any> {
  const b = await bases();
  if (!b.primary) throw new ApiError(0, "no Vizier server set (Settings)");
  try { return await one(b.primary, b, path, init, ms); }
  catch (e) { if (e instanceof ApiError && e.status === 0 && b.fallback) return one(b.fallback, b, path, init, ms + 4000); throw e; }
}
