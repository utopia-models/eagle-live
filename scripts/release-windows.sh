#!/usr/bin/env bash
# release-windows.sh: publish the signed Windows desktop app as a GitHub Release of utopia-models/eagle-live (fleet#12796).
# The same build path as deploy-app.sh (app/build.sh cross-compile + scripts/sign.sh with the release key), release profile,
# then one release v<version> (version from app/tauri.conf.json) with the asset eagle-live.exe and notes from CHANGELOG.md.
# eagle-live.utopiamodels.ai links https://github.com/utopia-models/eagle-live/releases/latest/download/eagle-live.exe, so every new
# release is the download with no site change.
#
#   bash scripts/release-windows.sh [--ref <git ref>] [--dry-run]
#     --dry-run   build and sign, print the notes, publish nothing
#   exit 1 = build failed · exit 2 = usage · exit 6 = not signed (a release is never published unsigned) · exit 7 = GitHub refused
#
# Run as user eagle on Ra (the toolchain deploy-app.sh names: ~/.cargo, cargo-xwin, ~/.local/llvm-shim with osslsigncode).
# Key: Infisical fleet-infra EAGLE_LIVE_CODESIGN_PFX_B64 / _PASSWORD via ~/.claude/scripts/infisical-get.sh, or the same names
# already in the environment. GitHub: GH_TOKEN (contents:write on utopia-models/eagle-live) or `gh auth token`; never printed.
set -uo pipefail
ref=origin/main; dry=0
while [ $# -gt 0 ]; do case "$1" in
  --ref) ref=${2:?--ref needs a value}; shift ;; --dry-run) dry=1 ;;
  *) echo "usage: $0 [--ref <git ref>] [--dry-run]" >&2; exit 2 ;; esac; shift; done
REPO=utopia-models/eagle-live
SRC="${EAGLE_LIVE_RELEASE_SRC:-$HOME/.cache/eagle-live-release-src}"
export LD_LIBRARY_PATH="$HOME/.local/llvm/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PATH="$HOME/.local/llvm-shim:$HOME/.cargo/bin:$PATH" CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$HOME/.cache/eagle-live-release-target}"

[ -d "$SRC/.git" ] || git clone -q --filter=blob:none "https://github.com/$REPO" "$SRC" || { echo "FAIL: clone"; exit 1; }
git -C "$SRC" fetch -q --tags origin && git -C "$SRC" checkout -q --detach "$ref" || { echo "FAIL: checkout $ref"; exit 1; }
sha=$(git -C "$SRC" rev-parse HEAD)
ver=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$SRC/app/tauri.conf.json") || { echo "FAIL: version"; exit 1; }
tag="v$ver"
echo "source  ${sha:0:9} $tag"

( cd "$SRC/app" && EAGLE_LIVE_PROFILE=release bash ./build.sh ) || { echo "FAIL: build"; exit 1; }
exe="$CARGO_TARGET_DIR/x86_64-pc-windows-msvc/release/eagle-live.exe"
[ -f "$exe" ] || { echo "FAIL: no $exe"; exit 1; }

if [ -z "${EAGLE_LIVE_CODESIGN_PFX_B64:-}" ] && [ -f "$HOME/.claude/scripts/infisical-get.sh" ]; then
  EAGLE_LIVE_CODESIGN_PFX_B64=$(bash "$HOME/.claude/scripts/infisical-get.sh" fleet-infra EAGLE_LIVE_CODESIGN_PFX_B64 prod 2>/dev/null)
  EAGLE_LIVE_CODESIGN_PFX_PASSWORD=$(bash "$HOME/.claude/scripts/infisical-get.sh" fleet-infra EAGLE_LIVE_CODESIGN_PFX_PASSWORD prod 2>/dev/null)
  export EAGLE_LIVE_CODESIGN_PFX_B64 EAGLE_LIVE_CODESIGN_PFX_PASSWORD
fi
out=$(mktemp -d)/eagle-live.exe
EAGLE_LIVE_CODESIGN_PFX_B64="${EAGLE_LIVE_CODESIGN_PFX_B64:-}" EAGLE_LIVE_CODESIGN_PFX_PASSWORD="${EAGLE_LIVE_CODESIGN_PFX_PASSWORD:-}" \
  bash "$SRC/scripts/sign.sh" "$exe" "$out" >/dev/null 2>&1 || { echo "FAIL: not signed (key or osslsigncode missing); nothing published"; exit 6; }
unset EAGLE_LIVE_CODESIGN_PFX_B64 EAGLE_LIVE_CODESIGN_PFX_PASSWORD
sum=$(sha256sum "$out" | cut -d' ' -f1)
echo "signed  $out sha256 $sum"

# Notes: the [Unreleased] (or [<ver>]) section of CHANGELOG.md, plus install, checksum and the certificate.
notes=$(python3 - "$SRC/CHANGELOG.md" "$ver" "$sum" <<'PY'
import re, sys
text, ver, sha = open(sys.argv[1]).read(), sys.argv[2], sys.argv[3]
sec = ""
for head in (rf"## \[{re.escape(ver)}\][^\n]*\n", r"## \[Unreleased\][^\n]*\n"):
    m = re.search(head + r"(.*?)(?=\n## \[|\Z)", text, re.S)
    if m and m.group(1).strip():
        sec = m.group(1).strip(); break
print(f"""Eagle Live {ver} for Windows (x64): the signed desktop app. One always-on-top window, hidden from screen capture, that your agent drives over HTTP or MCP.

## Install
1. Download `eagle-live.exe` below (needs Windows 10/11 with the WebView2 runtime, which Windows ships).
2. Run it. Point it at your Eagle Live server in `eagle-live.json` beside the exe (see the README).
3. Plans and price: https://eagle-live.utopiamodels.ai/#pricing ($49 per user per month; the server stays free to self-host under Apache-2.0).

## Signature
Authenticode SHA-256, timestamped. The signing certificate is `signing/eagle-live-codesign.crt` in this repo (self-signed: Windows SmartScreen may warn until it is trusted).
`sha256  {sha}  eagle-live.exe`

## Changes
{sec or 'First Windows release.'}
""")
PY
)
if [ "$dry" = 1 ]; then printf '%s\n' "$notes"; echo "DRY RUN: nothing published"; exit 0; fi

token="${GH_TOKEN:-$(gh auth token 2>/dev/null)}"; [ -n "$token" ] || { echo "FAIL: no GH_TOKEN"; exit 7; }
api() { curl -sS -H "Authorization: Bearer $token" -H "Accept: application/vnd.github+json" "$@"; }
rel=$(api "https://api.github.com/repos/$REPO/releases/tags/$tag")
id=$(printf '%s' "$rel" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("id") or "")')
if [ -z "$id" ]; then
  body=$(python3 -c 'import json,sys; print(json.dumps({"tag_name":sys.argv[1],"target_commitish":sys.argv[2],"name":"Eagle Live "+sys.argv[1]+" for Windows","body":sys.argv[3],"make_latest":"true"}))' "$tag" "$sha" "$notes")
  rel=$(api -X POST "https://api.github.com/repos/$REPO/releases" -d "$body")
  id=$(printf '%s' "$rel" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("id") or "")')
  [ -n "$id" ] || { echo "FAIL: create release: $(printf '%s' "$rel" | head -c 300)"; exit 7; }
fi
# Replace an earlier eagle-live.exe on the same release (a re-run of the same version).
old=$(api "https://api.github.com/repos/$REPO/releases/$id/assets" | python3 -c 'import json,sys; print(next((str(a["id"]) for a in json.load(sys.stdin) if a["name"]=="eagle-live.exe"), ""))')
[ -n "$old" ] && api -X DELETE "https://api.github.com/repos/$REPO/releases/assets/$old" >/dev/null
up=$(api -X POST -H "Content-Type: application/vnd.microsoft.portable-executable" --data-binary "@$out" \
  "https://uploads.github.com/repos/$REPO/releases/$id/assets?name=eagle-live.exe")
url=$(printf '%s' "$up" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("browser_download_url") or "")')
[ -n "$url" ] || { echo "FAIL: upload: $(printf '%s' "$up" | head -c 300)"; exit 7; }
echo "released $tag $url"
code=$(curl -s -o /dev/null -L -w '%{http_code}' "https://github.com/$REPO/releases/latest/download/eagle-live.exe")
echo "readback latest/download/eagle-live.exe -> HTTP $code"
[ "$code" = 200 ] || exit 7
