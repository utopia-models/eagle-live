// The Expo fingerprint decides "native change: needs a new APK" (scripts/publish-update.sh). app.config.ts `extra` carries the build sha and build time, which move on every
// publish, so with them hashed every second OTA was refused as a native change (12-18, #206). Skip the `extra` section: only native inputs move the fingerprint.
const { SourceSkips } = require("@expo/fingerprint");
module.exports = { sourceSkips: SourceSkips.ExpoConfigExtraSection };
