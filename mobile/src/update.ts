// Self-update from the nova OTA feed (T-005530). Pure logic: no React Native import, so `npm test` runs it under node.
// The feed is a directory with version.json, the shape publish-dpc-update.sh (fleet inbound/dpc) writes for the DPC's own OTA:
//   {"packageName":"com.utopia.vizier","versionCode":29433510,"versionName":"1.0.0","url":"http://…/vizier-1.0.0-29433510.apk","sha256":"…"}
// `url` may be relative to the feed (a bare file name); `apk` is accepted for it too. With neither, build-apk.sh's name vizier-<version>-<versionCode>.apk is used.

export const PACKAGE = "com.utopia.vizier";
export const DEFAULT_FEED = "http://100.71.25.43:8791/updates/vizier/";
export const CHECK_EVERY_MS = 6 * 3600_000;   // on launch, then every 6 h

export type Release = { versionCode: number; versionName: string; url: string; sha256: string; sha: string };

/** The feed directory (always ends in "/"), from a directory URL or a URL of its version.json. */
export function feedDir(feed: string): string {
  const f = (feed || DEFAULT_FEED).trim();
  if (/\/version\.json(\?.*)?$/.test(f)) return f.replace(/version\.json(\?.*)?$/, "");
  return f.endsWith("/") ? f : f + "/";
}
export const versionUrl = (feed: string) => feedDir(feed) + "version.json";

/** Parse version.json. Null when it is not a usable release for this app (another package, no versionCode, no sha256). */
export function parseRelease(body: unknown, feed: string, pkg = PACKAGE): Release | null {
  if (!body || typeof body !== "object") return null;
  const b = body as Record<string, unknown>;
  const p = b.packageName ?? b.package;
  if (p !== undefined && p !== pkg) return null;
  const versionCode = Number(b.versionCode);
  if (!Number.isInteger(versionCode) || versionCode <= 0) return null;
  const sha256 = String(b.sha256 ?? "").toLowerCase();
  if (!/^[0-9a-f]{64}$/.test(sha256)) return null;   // never install what cannot be verified
  const versionName = String(b.versionName ?? b.version ?? "");
  const file = String(b.url ?? b.apk ?? "") || `vizier-${versionName || "1.0.0"}-${versionCode}.apk`;
  const url = /^https?:\/\//.test(file) ? file : feedDir(feed) + file.replace(/^\.?\//, "");
  return { versionCode, versionName, url, sha256, sha: String(b.sha ?? b.commit ?? b.buildSha ?? "") };
}

/** Download only when the feed is strictly newer than what is installed. */
export const isNewer = (r: Release | null, installed: number) => !!r && r.versionCode > installed;

/** Is a check due? Launch always checks (last = 0); after that every CHECK_EVERY_MS, also on return to the foreground (JS timers sleep in the background). */
export const due = (last: number, now: number) => !last || now - last >= CHECK_EVERY_MS;

/** The cleartext hosts the network security config must allow for an http feed (https needs none). */
export function cleartextHost(feed: string): string | null {
  const m = /^http:\/\/([^/:]+)/.exec(feed.trim());
  return m ? m[1] : null;
}
