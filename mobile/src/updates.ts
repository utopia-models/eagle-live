// Self-updating (UTO-13905, policy from UTO-23242 = fleet Universe step 1, eagle/universe/app/src/updates.ts #17225): check on open and on return, at most every 6 h; download only on
// unmetered Wi-Fi/Ethernet; never reload mid-use or mid-take: a fetched update runs on the next cold start or on return after 5+ min away.
// Prior art: expo-updates "check on your own schedule" | https://docs.expo.dev/eas-update/download-updates/ | copy
import * as Updates from "expo-updates";
import { useEffect } from "react";
import { AppState, NativeModules, Platform } from "react-native";
import { applyOnResume, classify, decide, type Net } from "./updatePolicy";

/** Network class from NetInfo; "unknown" when this APK has no NetInfo native module (requiring the JS without it would throw). */
async function network(): Promise<Net> {
  if (!NativeModules.RNCNetInfo) return "unknown";
  try {
    const s = await require("@react-native-community/netinfo").fetch();
    if (s.isConnected === false) return "none";
    return classify(s.type, s.details?.isConnectionExpensive);
  } catch { return "metered"; }
}

// The update server serves the policy manifest only to a client that says policy=1 and, for the native ON_LOAD check, check=js. lc = last check (epoch s), persisted by expo-updates.
const param = (k: string, v: string | null) => Updates.setExtraParamAsync(k, v).catch(() => {});
let pending = false;

function deviceModel(): string {
  const c = (Platform.constants ?? {}) as { Brand?: string; Model?: string };
  return [c.Brand, c.Model].filter(Boolean).join(" ") || Platform.OS;
}

export async function maybeUpdate(now = Date.now()): Promise<string> {
  if (__DEV__ || Platform.OS === "web" || !Updates.isEnabled) return "off";
  await param("policy", "1");
  await param("model", deviceModel());
  const p = await Updates.getExtraParamsAsync().catch(() => ({} as Record<string, string>));
  if (!p.did) await param("did", Math.random().toString(36).slice(2, 10) + Date.now().toString(36));   // stable per install: tells phones apart in /app-versions
  if (p.check) await param("check", null);   // left over from a check the app was killed in
  const net = await network();
  if (decide(Number(p.lc || 0) * 1000, now, net) === "skip") return "skip:" + net;
  await param("check", "js");
  try {
    const r = await Updates.checkForUpdateAsync();
    await param("lc", String(Math.floor(now / 1000)));
    if (!r.isAvailable) return "none:" + net;
    const f = await Updates.fetchUpdateAsync();   // no reload here
    pending = pending || f.isNew;
    return "fetched:" + net;
  } catch { return "error"; } finally { await param("check", null); }
}

export function useAutoUpdate() {
  useEffect(() => {
    if (Platform.OS === "web") return;
    let hiddenAt = 0;
    const first = setTimeout(() => { void maybeUpdate(); }, 4000);
    const sub = AppState.addEventListener("change", st => {
      if (st !== "active") { if (!hiddenAt) hiddenAt = Date.now(); return; }
      const away = hiddenAt ? Date.now() - hiddenAt : 0;
      hiddenAt = 0;
      if (applyOnResume(pending, away)) { pending = false; void Updates.reloadAsync().catch(() => {}); return; }
      void maybeUpdate();
    });
    return () => { clearTimeout(first); sub.remove(); };
  }, []);
}

/** What Settings shows: which update is running (null id = the bundle embedded in the APK). */
export const updateInfo = () => Platform.OS === "web" ? null : ({ updateId: Updates.updateId ?? null, embedded: Updates.isEmbeddedLaunch, runtime: Updates.runtimeVersion ?? null });
