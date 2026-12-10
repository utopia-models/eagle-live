#!/usr/bin/env bash
# Build the Vizier APK in a COPY of mobile/ (never inside the repo checkout): expo prebuild + `gradlew --no-daemon assembleRelease`, signed with the vaulted key.
# Same pattern as eagle/mobile/update-server/build-apk.sh (#11585). Run on nova (JDK 17 + Android SDK at $ANDROID_HOME).
#   build-apk.sh <mobile-dir> <out-dir>
# Env: VIZIER_KEYSTORE (path to the .p12), VIZIER_KEYSTORE_PASSWORD_FILE (file holding the password), VIZIER_VERSION_CODE (default 1),
#      EAGLE_ACCESS_ID / EAGLE_ACCESS_SECRET (Cloudflare Access service token baked in for the public fallback route; from Infisical, never committed).
# Keystore and password live in Infisical (fleet-infra VIZIER_MOBILE_UPLOAD_KEYSTORE_B64 / _PASSWORD); whoever runs this fetches them to a 0600 file first.
set -euo pipefail
# one APK build at a time on nova, capped (12-08 load 90): re-exec through the shared wrapper (fleet lib/_infra/scripts/apk-build-run)
[ -z "${APK_BUILD_HELD:-}" ] && [ -x /usr/local/sbin/apk-build-run ] && exec /usr/local/sbin/apk-build-run "$0" "$@"
SRC="$(realpath "${1:?mobile dir}")"; mkdir -p "${2:?out dir}"; OUT="$(realpath "$2")"
: "${VIZIER_KEYSTORE:?}" "${VIZIER_KEYSTORE_PASSWORD_FILE:?}"
ANDROID_HOME="${ANDROID_HOME:-$HOME/android-sdk}"; export ANDROID_HOME ANDROID_SDK_ROOT="$ANDROID_HOME" VIZIER_VERSION_CODE="${VIZIER_VERSION_CODE:-1}" VIZIER_BUILD_SHA="${VIZIER_BUILD_SHA:-$(git -C "$SRC" rev-parse --short=12 HEAD:mobile/src 2>/dev/null || echo dev)}"
W="$(mktemp -d "${TMPDIR:-/tmp}/vizier-apk.XXXXXX")"; trap 'rm -rf "$W"' EXIT
mkdir -p "$OUT"
rsync -a --exclude node_modules --exclude /android --exclude /ios --exclude /.expo "$SRC/" "$W/"   # anchored: modules/vizier-updater/android is source, only the generated top-level android/ is skipped
cd "$W"
P="$(cat "$VIZIER_KEYSTORE_PASSWORD_FILE")"
npm ci --no-audit --no-fund --loglevel=error
CI=1 npx expo prebuild -p android --clean --no-install >/dev/null
echo "sdk.dir=$ANDROID_HOME" > android/local.properties
# The leading \n matters: expo prebuild writes gradle.properties WITHOUT a trailing newline, so without it the first line fuses onto `expo.inlineModules.watchedDirectories=[]` and expo-modules-autolinking fails to JSON.parse it (:expo:generateInlineModules, since #75).
# Signing secrets go in the copy's gradle.properties (0600, inside $W, removed by the EXIT trap), never on argv where `ps` shows them.
( umask 077; printf '\n%s\n' "android.injected.signing.store.file=$VIZIER_KEYSTORE" "android.injected.signing.store.password=$P" \
  "android.injected.signing.key.alias=vizier" "android.injected.signing.key.password=$P" >> android/gradle.properties )
(cd android && ./gradlew --no-daemon --max-workers=4 -q assembleRelease \
  -x lintVitalAnalyzeRelease -x lintVitalReportRelease -x lintVitalRelease -PreactNativeArchitectures="${ABIS:-arm64-v8a}")
APK="android/app/build/outputs/apk/release/app-release.apk"
VER="$(npx expo config --json --type public | node -pe 'JSON.parse(require("fs").readFileSync(0,"utf8")).version')"
cp "$APK" "$OUT/vizier-$VER-$VIZIER_VERSION_CODE.apk"
printf '{"package":"com.utopia.vizier","version":"%s","versionCode":%s,"sha256":"%s","builtAt":"%s"}\n' "$VER" "$VIZIER_VERSION_CODE" "$(sha256sum "$APK" | cut -d' ' -f1)" "$(date -u +%FT%TZ)" | tee "$OUT/vizier-build.json"
