#!/usr/bin/env bash
# Export the web build into app/expo-web (committed; the Vizier server serves it at /app/, no build step on Ra). The build id is the git tree hash of
# mobile/, the same one build-apk.sh bakes into the APK, so Settings shows one id on the laptop and on the phone for the same source.
set -euo pipefail
cd "$(dirname "$0")/.."
export VIZIER_BUILD_SHA="${VIZIER_BUILD_SHA:-$(git rev-parse --short=12 HEAD:mobile/src)}" VIZIER_BUILT_AT="${VIZIER_BUILT_AT:-$(date -u +%FT%TZ)}"
rm -rf ../app/expo-web
npx expo export -p web --clear --output-dir ../app/expo-web
echo "build $VIZIER_BUILD_SHA"
