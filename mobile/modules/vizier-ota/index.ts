// Vizier self-update (UTO-12431). Android only; every call is a no-op elsewhere (web, the laptop window).
import { Platform } from "react-native";
import { requireOptionalNativeModule } from "expo";

type Native = { check(why: string): Promise<string>; status(): string; openInstallSettings(): void };
const N: Native | null = Platform.OS === "android" ? requireOptionalNativeModule<Native>("VizierOta") : null;

export const otaStatus = (): string => (N ? N.status() : "");
export const otaCheck = (why: string): Promise<string> => (N ? N.check(why) : Promise.resolve(""));
export const otaOpenInstallSettings = (): void => { N?.openInstallSettings(); };

const EVERY_MS = 10 * 60_000;
let timer: ReturnType<typeof setInterval> | null = null;
/** Check on launch and every 10 min while the app process lives (the native JobScheduler covers the rest). Idempotent. */
export function startOta(): void {
  if (!N || timer) return;
  otaCheck("launch").catch(() => {});
  timer = setInterval(() => { otaCheck("timer").catch(() => {}); }, EVERY_MS);
}
