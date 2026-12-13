#!/usr/bin/env bash
# sign.sh <in.exe> <out.exe>: Authenticode-sign a Windows binary with osslsigncode (SHA-256, RFC 3161 timestamp),
# then verify the signature against the published certificate in signing/.
#   EAGLE_LIVE_CODESIGN_PFX_B64       the PKCS#12 (cert + key), base64       (CI secret; never committed)
#   EAGLE_LIVE_CODESIGN_PFX_PASSWORD  its password                           (CI secret)
#   EAGLE_LIVE_TIMESTAMP_URL          RFC 3161 server (default http://timestamp.digicert.com)
set -euo pipefail
in=${1:?in.exe}; out=${2:?out.exe}
: "${EAGLE_LIVE_CODESIGN_PFX_B64:?not set}" "${EAGLE_LIVE_CODESIGN_PFX_PASSWORD:?not set}"
here=$(cd "$(dirname "$0")/.." && pwd)
d=$(mktemp -d); trap 'rm -rf "$d"' EXIT
printf '%s' "$EAGLE_LIVE_CODESIGN_PFX_B64" | base64 -d > "$d/k.pfx"
printf '%s' "$EAGLE_LIVE_CODESIGN_PFX_PASSWORD" > "$d/pw"
osslsigncode sign -pkcs12 "$d/k.pfx" -readpass "$d/pw" -h sha256 \
  -n "Eagle Live" -i "https://github.com/utopia-models/eagle-live" \
  -ts "${EAGLE_LIVE_TIMESTAMP_URL:-http://timestamp.digicert.com}" -in "$in" -out "$out"
# verify: the signature chains to our published certificate (self-signed today, so it is its own CA)
osslsigncode verify -CAfile "$here/signing/eagle-live-codesign.crt" -in "$out"
