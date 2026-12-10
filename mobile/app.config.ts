import type { ExpoConfig } from "expo/config";

// Vizier: the script reader for Tyler's phone (UTO-10212). A SEPARATE Android app (not inside Eagle Eye). Amber on near-black (Radix sand + amber, shadcn tokens via NativeWind).
// It reads the Vizier queue from Ra through the Eagle host (/api/vizier/*), the same two routes Eagle Eye uses:
// the tailnet IP over http first (WireGuard encrypts it, no DNS to break), the public origin + Cloudflare Access service token as the fallback.
import theme from "./src/theme.json";
const INK = theme.background;
// The self-update feed (T-005530): a directory holding version.json and the APK. nova's OTA feed by default; VIZIER_UPDATES_URL at build time,
// or vizier://updates?feed=<url> on the phone, points it elsewhere. An http feed host is added to the cleartext allow-list below.
const UPDATES = process.env.VIZIER_UPDATES_URL || "http://100.71.25.43:8791/updates/vizier/";
const API = process.env.VIZIER_API_URL || "http://100.127.249.81:8798";
const httpHost = (u: string) => /^http:\/\/([^/:]+)/.exec(u)?.[1];
const CLEARTEXT = [...new Set(["100.127.249.81", httpHost(API), httpHost(UPDATES)].filter((h): h is string => !!h))];

const config: ExpoConfig = {
  name: "Vizier",
  slug: "vizier",
  scheme: "vizier",
  version: "1.0.0",
  orientation: "portrait",
  icon: "./assets/icon.png",
  userInterfaceStyle: "dark",
  backgroundColor: INK,
  android: {
    package: "com.utopia.vizier",
    versionCode: Number(process.env.VIZIER_VERSION_CODE || 1),   // build-apk.sh sets it (one higher every build)
    adaptiveIcon: { backgroundColor: INK, foregroundImage: "./assets/icon-foreground.png", monochromeImage: "./assets/icon-mono.png" },
    predictiveBackGestureEnabled: false,
    permissions: ["INTERNET", "RECORD_AUDIO"],
  },
  web: { bundler: "metro", output: "single", favicon: "./assets/icon.png" },
  experiments: { baseUrl: "/app" },   // the web export is served by the Vizier server at /app/
  plugins: [
    "expo-sqlite",
    ["./plugins/withTailnetCleartext.js", { hosts: CLEARTEXT }],   // cleartext http ONLY to Ra's tailnet IP and the update feed host; everything else https
    ["expo-speech-recognition", { microphonePermission: "Vizier listens on the phone to follow your voice and to hear \"start\" and \"stop\".", speechRecognitionPermission: "Vizier uses on-device speech recognition (works offline).", androidSpeechServicePackages: ["com.google.android.as", "com.google.android.googlequicksearchbox"] }],
    ["expo-splash-screen", { backgroundColor: INK, image: "./assets/icon-foreground.png", imageWidth: 180 }],
  ],
  // The Access service token (fleet-infra EAGLE_ACCESS_CLIENT_ID/SECRET) is injected at APK build, never committed.
  extra: {
    buildSha: process.env.VIZIER_BUILD_SHA || "dev",   // build-apk.sh and the web build set it to the git sha: Settings shows it on every surface
    builtAt: process.env.VIZIER_BUILT_AT || "",
    api: API,
    updates: UPDATES,
    fallback: process.env.VIZIER_FALLBACK_URL || "https://eagle.utopiamodels.ai",
    access: { id: process.env.EAGLE_ACCESS_ID || "", secret: process.env.EAGLE_ACCESS_SECRET || "" },
  },
};
export default config;
