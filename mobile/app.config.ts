import type { ExpoConfig } from "expo/config";

// Vizier: the phone app for a Vizier server (UTO-10212). It reads the Vizier queue through the server's /api/vizier/* routes.
// No server is built in (UTO-12644): a standalone user sets theirs at runtime on the pairing screen (Settings) or with a pairing
// link vizier://pair?server=<url>&t=<token>, the way a self-hosted Supabase client is pointed at its own API URL.
// A tenant's private connector pack may bake a default in at build time (all optional, all empty here):
//   VIZIER_API_URL        default server
//   VIZIER_FALLBACK_URL   a second route to the same server (e.g. a public origin behind an access proxy)
//   VIZIER_ACCESS_ID / VIZIER_ACCESS_SECRET   access-proxy service token sent only to the fallback (EAGLE_ACCESS_* still read)
//   VIZIER_CLEARTEXT_HOSTS  comma list of hosts allowed over plain http on Android (default: none; an http VIZIER_API_URL host is added)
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
    permissions: ["INTERNET", "RECORD_AUDIO"],
  },
  web: { bundler: "metro", output: "single", favicon: "./assets/icon.png" },
  experiments: { baseUrl: "/app" },   // the web export is served by the Vizier server at /app/
  plugins: [
    "expo-sqlite",
    "./plugins/withTailnetCleartext.js",   // cleartext http ONLY to the hosts the build names (none by default); everything else https
    ["expo-speech-recognition", { microphonePermission: "Vizier listens on the phone to follow your voice and to hear \"start\" and \"stop\".", speechRecognitionPermission: "Vizier uses on-device speech recognition (works offline).", androidSpeechServicePackages: ["com.google.android.as", "com.google.android.googlequicksearchbox"] }],
    ["expo-splash-screen", { backgroundColor: INK, image: "./assets/icon-foreground.png", imageWidth: 180 }],
  ],
  // A tenant's access token is injected at APK build, never committed.
  extra: {
    buildSha: process.env.VIZIER_BUILD_SHA || "dev",   // build-apk.sh and the web build set it to the git sha: Settings shows it on every surface
    builtAt: process.env.VIZIER_BUILT_AT || "",
    api: process.env.VIZIER_API_URL || "",            // default none: set at runtime on the pairing screen
    fallback: process.env.VIZIER_FALLBACK_URL || "",
    access: { id: process.env.VIZIER_ACCESS_ID || process.env.EAGLE_ACCESS_ID || "", secret: process.env.VIZIER_ACCESS_SECRET || process.env.EAGLE_ACCESS_SECRET || "" },
  },
};
export default config;
