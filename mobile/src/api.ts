// Talks to Eagle Live on Ra through the Eagle host. Tailnet IP over http first; the public origin with the Cloudflare Access token when that cannot be reached.
import Constants from "expo-constants";
import { Platform } from "react-native";

const X = (Constants.expoConfig?.extra ?? {}) as { api: string; fallback: string; access?: { id?: string; secret?: string } };
// On the web build (the laptop Tauri window, or a browser) Eagle Live serves the app itself: same origin, no token. On the phone: tailnet, then public.
const WEB = Platform.OS === "web" && typeof window !== "undefined" ? window.location.origin : "";
export const TAILNET = WEB || X.api;
export const PUBLIC = WEB ? "" : X.fallback;
const access = (base: string): Record<string, string> => X.access?.id && X.access?.secret && base === PUBLIC ? { "CF-Access-Client-Id": X.access.id, "CF-Access-Client-Secret": X.access.secret } : {};

export class ApiError extends Error { constructor(public status: number, m: string) { super(m); } }

async function one(base: string, path: string, init: RequestInit | undefined, ms: number) {
  let r: Response;
  try { r = await fetch(base + path, { ...init, headers: { accept: "application/json", ...access(base), ...(init?.headers ?? {}) }, signal: AbortSignal.timeout(ms) }); }
  catch { throw new ApiError(0, "no answer from " + base.replace(/^https?:\/\//, "")); }
  const body: any = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiError(r.status, body?.error || "HTTP " + r.status);
  return body;
}

/** One call: the tailnet first, the public host when the tailnet cannot be reached at all (status 0). Throws ApiError(0) when neither answers (offline). */
export async function call(path: string, init?: RequestInit, ms = 8000): Promise<any> {
  try { return await one(TAILNET, path, init, ms); }
  catch (e) {
    if (!(e instanceof ApiError) || e.status !== 0) throw e;
    if (PUBLIC) return one(PUBLIC, path, init, ms + 4000);
    return one(TAILNET, path, init, ms); // one retry: a single dropped packet on the tailnet is not an outage
  }
}
