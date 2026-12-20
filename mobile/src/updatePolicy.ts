// Pure part of the OTA policy (Universe step 1, copied from fleet eagle/universe/app/src/updates.ts #17225): no react-native imports, so tsx tests run it.
export const CHECK_EVERY_MS = 6 * 3600 * 1000;
export const APPLY_AFTER_AWAY_MS = 5 * 60 * 1000;
export type Net = "wifi" | "metered" | "none" | "unknown";

/** "unknown" = an APK without the NetInfo native module: it cannot tell Wi-Fi from mobile data, so it keeps the 6 h pace. */
export function decide(lastCheckMs: number, nowMs: number, net: Net): "skip" | "download" {
  if (net === "metered" || net === "none") return "skip";
  if (lastCheckMs && nowMs - lastCheckMs < CHECK_EVERY_MS) return "skip";
  return "download";
}

/** Apply a downloaded update on return only after a real absence, never mid-use or mid-take. */
export const applyOnResume = (pending: boolean, awayMs: number): boolean => pending && awayMs >= APPLY_AFTER_AWAY_MS;

/** NetInfo's answer as a class; anything not clearly unmetered is "metered". */
export function classify(type: string, expensive: boolean | undefined | null): Net {
  if (type === "none") return "none";
  if (type === "cellular" || expensive === true) return "metered";
  if (type === "wifi" || type === "ethernet") return "wifi";
  return type === "vpn" && expensive === false ? "wifi" : "metered";
}
