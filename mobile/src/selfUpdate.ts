// Vizier updates itself from the nova OTA feed (T-005530): on launch and every 6 h it reads <feed>/version.json; a higher versionCode is
// downloaded, checked (sha256, package, versionCode) and handed to the PackageInstaller, which shows Android's install prompt. No adb.
// The feed URL: the build's VIZIER_UPDATES_URL (app.config.ts extra.updates), overridden on the phone by vizier://updates?feed=<url> (stored in kv).
// Android only; the web build (the laptop window) is served by Vizier itself and never self-updates.
import Constants from "expo-constants";
import { useEffect, useSyncExternalStore } from "react";
import { AppState, Linking, Platform } from "react-native";
import { Updater } from "../modules/vizier-updater";
import { getKv, setKv } from "./db";
import { DEFAULT_FEED, due, isNewer, parseRelease, versionUrl } from "./update";

const BUILT_IN = ((Constants.expoConfig?.extra ?? {}) as { updates?: string }).updates || DEFAULT_FEED;
export const feedUrl = async () => (await getKv<string>("updates_url", "")) || BUILT_IN;

// The last check, for Settings
let status = { feed: BUILT_IN, state: Updater ? "not checked yet" : "not available on this build", at: 0, installed: Updater?.installedVersionCode() ?? 0, feedVersion: 0 };
const subs = new Set<() => void>();
const set = (p: Partial<typeof status>) => { status = { ...status, ...p }; subs.forEach(f => f()); };
export const useUpdateStatus = () => useSyncExternalStore(f => { subs.add(f); return () => { subs.delete(f); }; }, () => status);

let busy = false;
export async function checkForUpdate(why: string): Promise<string> {
  if (!Updater || busy) return status.state;
  busy = true;
  try {
    const feed = await feedUrl();
    const installed = Updater.installedVersionCode();
    set({ feed, installed, at: Date.now() });
    let body: unknown;
    try {
      const r = await fetch(versionUrl(feed) + "?t=" + Date.now(), { headers: { accept: "application/json" }, signal: AbortSignal.timeout(15000) });
      if (!r.ok) throw new Error("HTTP " + r.status);
      body = await r.json();
    } catch (e: any) { set({ state: `feed unreachable (${e?.message || e})` }); return status.state; }
    const rel = parseRelease(body, feed);
    if (!rel) { set({ state: "feed has no usable release for com.utopia.vizier" }); return status.state; }
    set({ feedVersion: rel.versionCode });
    if (!isNewer(rel, installed)) { set({ state: `up to date (${installed})` }); return status.state; }
    if (!Updater.canInstall()) {
      // Android asks once per app for "Install unknown apps"; send the user to that switch, the next check installs
      set({ state: `update ${rel.versionCode} ready: allow "Install unknown apps" for Vizier` });
      if (why !== "timer") Updater.openInstallSettings();
      return status.state;
    }
    set({ state: `downloading ${rel.versionCode}` });
    const r = await Updater.install(rel.url, rel.sha256, rel.versionCode);
    set({ state: r.startsWith("committed") ? `installing ${rel.versionCode}: confirm Android's prompt` : r });
    return status.state;
  } catch (e: any) {
    set({ state: "update failed: " + (e?.message || e) });
    return status.state;
  } finally { busy = false; }
}

const takeFeed = async (url?: string | null) => {
  const m = url && url.match(/^vizier:\/\/updates\?(?:.*&)?feed=([^&]+)/);
  if (!m) return false;
  const f = decodeURIComponent(m[1]);
  if (!/^https?:\/\//.test(f)) return false;
  await setKv("updates_url", f);
  return true;
};

/** Launch check, then every 6 h: an interval while the app runs, and on each return to the foreground once 6 h have passed. */
export function useSelfUpdate() {
  useEffect(() => {
    if (Platform.OS !== "android" || !Updater) return;
    let last = 0;
    const run = (why: string) => { if (!due(last, Date.now())) return; last = Date.now(); checkForUpdate(why); };
    run("launch");
    const t = setInterval(() => run("timer"), 15 * 60_000);   // due() holds it to one check per 6 h
    const a = AppState.addEventListener("change", s => { if (s === "active") run("foreground"); });
    Linking.getInitialURL().then(u => takeFeed(u).then(ok => { if (ok) { last = 0; run("feed changed"); } }));
    const l = Linking.addEventListener("url", e => { takeFeed(e.url).then(ok => { if (ok) { last = 0; run("feed changed"); } }); });
    return () => { clearInterval(t); a.remove(); l.remove(); };
  }, []);
}
