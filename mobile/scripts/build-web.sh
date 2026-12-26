#!/usr/bin/env bash
# Export the web build into app/expo-web (committed; the Eagle Live server serves it at /app/, no build step on Ra). The build id is the git tree hash of
# mobile/, the same one build-apk.sh bakes into the APK, so Settings shows one id on the laptop and on the phone for the same source.
set -euo pipefail
cd "$(dirname "$0")/.."
export EAGLE_LIVE_BUILD_SHA="${EAGLE_LIVE_BUILD_SHA:-$(git rev-parse --short=12 HEAD:mobile/src)}" EAGLE_LIVE_BUILT_AT="${EAGLE_LIVE_BUILT_AT:-$(date -u +%FT%TZ)}"
rm -rf ../app/expo-web
npx expo export -p web --clear --output-dir ../app/expo-web
cp assets/favicon.ico ../app/expo-web/favicon.ico   # Expo redraws its own from icon.png; ship the brand file (fleet#19180)
echo "build $EAGLE_LIVE_BUILD_SHA"
