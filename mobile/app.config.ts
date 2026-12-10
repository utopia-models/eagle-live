import type { ExpoConfig } from "expo/config";

// Vizier: the script reader for Tyler's phone (UTO-10212). A SEPARATE Android app (not inside Eagle Eye). Amber on near-black (Radix sand + amber, shadcn tokens via NativeWind).
// It reads the Vizier queue from Ra through the Eagle host (/api/vizier/*), the same two routes Eagle Eye uses:
// the tailnet IP over http first (WireGuard encrypts it, no DNS to break), the public origin + Cloudflare Access service token as the fallback.
import theme from "./src/theme.json";
const INK = theme.background;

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
    permissions: ["INTERNET", "RECORD_AUDIO", "REQUEST_INSTALL_PACKAGES", "UPDATE_PACKAGES_WITHOUT_USER_ACTION", "RECEIVE_BOOT_COMPLETED"]   // the last three: self-update (modules/vizier-ota),
  },
  web: { bundler: "metro", output: "single", favicon: "./assets/icon.png" },
  experiments: { baseUrl: "/app" },   // the web export is served by the Vizier server at /app/
  plugins: [
    "expo-sqlite",
    "./plugins/withTailnetCleartext.js",   // cleartext http ONLY to Ra's tailnet IP; everything else https
    ["expo-speech-recognition", { microphonePermission: "Vizier listens on the phone to follow your voice and to hear \"start\" and \"stop\".", speechRecognitionPermission: "Vizier uses on-device speech recognition (works offline).", androidSpeechServicePackages: ["com.google.android.as", "com.google.android.googlequicksearchbox"] }],
    ["expo-splash-screen", { backgroundColor: INK, image: "./assets/icon-foreground.png", imageWidth: 180 }],
  ],
  // The Access service token (fleet-infra EAGLE_ACCESS_CLIENT_ID/SECRET) is injected at APK build, never committed.
  extra: {
    buildSha: process.env.VIZIER_BUILD_SHA || "dev",   // build-apk.sh and the web build set it to the git sha: Settings shows it on every surface
    builtAt: process.env.VIZIER_BUILT_AT || "",
    api: process.env.VIZIER_API_URL || "http://100.127.249.81:8798",
    fallback: process.env.VIZIER_FALLBACK_URL || "https://eagle.utopiamodels.ai",
    access: { id: process.env.EAGLE_ACCESS_ID || "", secret: process.env.EAGLE_ACCESS_SECRET || "" },
  },
};
export default config;
