#!/usr/bin/env bash
# publish-update.sh: build Eagle Live for Windows, sign it twice (Authenticode, then the updater's minisign signature) and
# publish it to the signed update feed the running app reads (app/tauri.conf.json plugins.updater.endpoints), so every
# merge reaches the laptop with no hand install (UTO-14403). The same scheme as Eagle Eye desktop (fleet
# eagle/desktop/scripts/deploy.sh), pointed at this app; release-windows.sh and deploy-app.sh are unchanged.
#
#   bash scripts/publish-update.sh                 build origin/main -> sign -> publish the feed
#   bash scripts/publish-update.sh --if-new        the same, but exit 0 at once when the feed already carries origin/main's
#                                                  commit (for a timer or the gitops hook on Ra: "every merge")
#   bash scripts/publish-update.sh --ref <ref>     another commit
#   bash scripts/publish-update.sh --dry-run       build and sign, publish nothing
#   bash scripts/publish-update.sh --init-key      once: make the updater key pair (cargo tauri signer generate) and vault it
#                                                  (Infisical fleet-infra); prints the public key only
#   exit 1 = build/sign failed · 2 = usage · 6 = a key is missing (never published unsigned) · 7 = GitHub refused
#
# The feed: one GitHub release of this public repo, tag `updater` (a prerelease, never "latest", so the public
# eagle-live.exe download of release-windows.sh is untouched), with two assets replaced on every publish:
#   eagle-live.exe   the Authenticode-signed exe
#   latest.json      {"version", "notes", "pub_date", "platforms": {"windows-x86_64": {"signature", "url"}}}
# The app reads https://github.com/utopia-models/eagle-live/releases/download/updater/latest.json: plain https, so it
# updates on any network, Tailscale or not. It checks the minisign signature against the public key baked in at build
# time (app/build.rs EAGLE_LIVE_UPDATER_PUBKEY); a feed signed with any other key is refused.
#
# Run as user eagle on Ra (deploy-app.sh's toolchain: ~/.cargo, cargo-xwin, ~/.local/llvm-shim with osslsigncode).
# Keys (Infisical fleet-infra through ~/.claude/scripts/infisical-get.sh, or the same names in the environment; never
# printed, never in a file outside a mktemp dir removed on exit):
#   EAGLE_LIVE_CODESIGN_PFX_B64 / EAGLE_LIVE_CODESIGN_PFX_PASSWORD     the Authenticode key (signing/README.md)
#   EAGLE_LIVE_UPDATER_KEY / EAGLE_LIVE_UPDATER_KEY_PASSWORD   the updater's minisign secret key (tauri signer format)
#   EAGLE_LIVE_UPDATER_PUBKEY                                  its public key, baked into the exe
# GitHub: GH_TOKEN (contents:write on utopia-models/eagle-live) or `gh auth token`.
set -uo pipefail
mode=publish; ref=origin/main; ifnew=0
while [ $# -gt 0 ]; do case "$1" in
  --ref) ref=${2:?--ref needs a value}; shift ;; --dry-run) mode=dry ;; --init-key) mode=init-key ;; --if-new) ifnew=1 ;;
  *) echo "usage: $0 [--ref <git ref>] [--if-new] [--dry-run] | --init-key" >&2; exit 2 ;; esac; shift; done
REPO=utopia-models/eagle-live
TAG=updater
SRC="${EAGLE_LIVE_UPDATE_SRC:-$HOME/.cache/eagle-live-update-src}"
FEED="https://github.com/$REPO/releases/download/$TAG"
export LD_LIBRARY_PATH="$HOME/.local/llvm/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PATH="$HOME/.local/llvm-shim:$HOME/.cargo/bin:$PATH" CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$HOME/.cache/eagle-live-update-target}"
getk() { [ -n "${!1:-}" ] && { printf '%s' "${!1}"; return; }; bash "$HOME/.claude/scripts/infisical-get.sh" fleet-infra "$1" prod 2>/dev/null; }
tauri_cli() { command -v cargo-tauri >/dev/null || cargo install --locked tauri-cli --version '^2' >/dev/null 2>&1; command -v cargo-tauri >/dev/null; }
t0=$(date +%s.%N); lap() { awk -v n="$1" -v a="$2" -v b="$(date +%s.%N)" 'BEGIN { printf "%-8s %6.1f s\n", n, b - a }'; }

if [ "$mode" = init-key ]; then
  [ -n "$(getk EAGLE_LIVE_UPDATER_PUBKEY)" ] && { echo "already vaulted: EAGLE_LIVE_UPDATER_PUBKEY = $(getk EAGLE_LIVE_UPDATER_PUBKEY)"; exit 0; }
  tauri_cli || { echo "FAIL: tauri-cli (cargo install tauri-cli) not available"; exit 1; }
  d=$(mktemp -d); trap 'rm -rf "$d"' EXIT
  pw=$(head -c 24 /dev/urandom | base64 | tr -d '/+=')
  cargo tauri signer generate --ci -p "$pw" -w "$d/k" >/dev/null 2>&1 || { echo "FAIL: signer generate"; exit 1; }
  ok=1
  cat "$d/k"        | bash "$HOME/.claude/scripts/infisical-set.sh" fleet-infra EAGLE_LIVE_UPDATER_KEY >/dev/null || ok=0
  printf '%s' "$pw" | bash "$HOME/.claude/scripts/infisical-set.sh" fleet-infra EAGLE_LIVE_UPDATER_KEY_PASSWORD >/dev/null || ok=0
  cat "$d/k.pub"    | bash "$HOME/.claude/scripts/infisical-set.sh" fleet-infra EAGLE_LIVE_UPDATER_PUBKEY >/dev/null || ok=0
  [ "$ok" = 1 ] || { echo "FAIL: vault write (infisical-set.sh); nothing kept"; exit 1; }
  echo "vaulted EAGLE_LIVE_UPDATER_KEY{,_PASSWORD}; public key: $(cat "$d/k.pub")"
  exit 0
fi

# ---- source + version: 0.<UTC date>.<UTC hhmm> (e.g. 0.20261212.130), always newer than the last publish and than the
#      hand-installed 0.3.x builds, so the updater takes it; the commit rides in the notes
s=$(date +%s.%N)
[ -d "$SRC/.git" ] || git clone -q --filter=blob:none "https://github.com/$REPO" "$SRC" || { echo "FAIL: clone"; exit 1; }
git -C "$SRC" fetch -q origin && git -C "$SRC" checkout -q --force --detach "$ref" || { echo "FAIL: checkout $ref"; exit 1; }
sha=$(git -C "$SRC" rev-parse --short=12 HEAD)
if [ "$ifnew" = 1 ]; then
  cur=$(curl -sfL -m 20 "$FEED/latest.json" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("notes",""))' 2>/dev/null)
  case "$cur" in *"($sha)"*) echo "feed already carries $sha: nothing to do"; exit 0 ;; esac
fi
ver="0.$(date -u +%Y%m%d).$((10#$(date -u +%H%M)))"
python3 - "$SRC/app/tauri.conf.json" "$ver" <<'PY' || { echo "FAIL: version"; exit 1; }
import json, sys
p, v = sys.argv[1], sys.argv[2]; c = json.load(open(p)); c["version"] = v; json.dump(c, open(p, "w"), indent=2)
PY
echo "source  $sha eagle-live $ver"
lap source "$s"

# ---- build (release profile; the updater's public key is baked in: a build without it would never update, so refused)
b=$(date +%s.%N)
pub=$(getk EAGLE_LIVE_UPDATER_PUBKEY)
[ -n "$pub" ] || { git -C "$SRC" checkout -q -- app/tauri.conf.json; echo "FAIL: no EAGLE_LIVE_UPDATER_PUBKEY in the vault (run: bash $0 --init-key)"; exit 6; }
log=$(mktemp)
( cd "$SRC/app" && EAGLE_LIVE_GIT_SHA="$sha" EAGLE_LIVE_UPDATER_PUBKEY="$pub" EAGLE_LIVE_PROFILE=release bash ./build.sh ) >"$log" 2>&1; rc=$?
grep -E '^error|Compiling eagle-live|Finished' "$log"; [ "$rc" = 0 ] || tail -8 "$log"; rm -f "$log"
git -C "$SRC" checkout -q -- app/tauri.conf.json
EXE="$CARGO_TARGET_DIR/x86_64-pc-windows-msvc/release/eagle-live.exe"
[ "$rc" = 0 ] && [ -f "$EXE" ] || { echo "FAIL: build (exit $rc)"; exit 1; }
lap build "$b"

# ---- Authenticode, then the minisign signature over the signed exe (the bytes the app downloads)
g=$(date +%s.%N)
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
out="$work/eagle-live.exe"
pfx=$(getk EAGLE_LIVE_CODESIGN_PFX_B64); pw=$(getk EAGLE_LIVE_CODESIGN_PFX_PASSWORD)
if [ ${#pfx} -gt 100 ] && [ -n "$pw" ] && command -v osslsigncode >/dev/null; then
  EAGLE_LIVE_CODESIGN_PFX_B64="$pfx" EAGLE_LIVE_CODESIGN_PFX_PASSWORD="$pw" bash "$SRC/scripts/sign.sh" "$EXE" "$out" >/dev/null 2>&1 \
    || { echo "FAIL: Authenticode signing (scripts/sign.sh)"; exit 1; }
else
  echo "FAIL: no Authenticode key or osslsigncode (EAGLE_LIVE_CODESIGN_PFX_B64); an update is never published unsigned"; exit 6
fi
unset pfx pw
key=$(getk EAGLE_LIVE_UPDATER_KEY); kpw=$(getk EAGLE_LIVE_UPDATER_KEY_PASSWORD)
[ -n "$key" ] || { echo "FAIL: no EAGLE_LIVE_UPDATER_KEY in the vault (run: bash $0 --init-key)"; exit 6; }
tauri_cli || { echo "FAIL: tauri-cli (cargo install tauri-cli) not available"; exit 1; }
TAURI_SIGNING_PRIVATE_KEY="$key" TAURI_SIGNING_PRIVATE_KEY_PASSWORD="$kpw" cargo tauri signer sign "$out" >/dev/null 2>&1 \
  && [ -s "$out.sig" ] || { echo "FAIL: updater signing"; exit 1; }
unset key kpw
python3 - "$work/latest.json" "$ver" "$FEED/eagle-live.exe" "$out.sig" "$sha" <<'PY' || { echo "FAIL: latest.json"; exit 1; }
import datetime, json, sys
path, ver, url, sig, sha = sys.argv[1:]
json.dump({"version": ver, "notes": f"Eagle Live {ver} ({sha})",
           "pub_date": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "platforms": {"windows-x86_64": {"signature": open(sig).read().strip(), "url": url}}}, open(path, "w"), indent=2)
PY
echo "signed  $out sha256 $(sha256sum "$out" | cut -d' ' -f1)"
lap sign "$g"
[ "$mode" = dry ] && { cat "$work/latest.json"; echo "DRY RUN: nothing published"; lap total "$t0"; exit 0; }

# ---- publish: the exe first, latest.json last, so a reader never sees a version whose exe is not there yet
p=$(date +%s.%N)
token="${GH_TOKEN:-$(gh auth token 2>/dev/null)}"; [ -n "$token" ] || { echo "FAIL: no GH_TOKEN"; exit 7; }
api() { curl -sS -H "Authorization: Bearer $token" -H "Accept: application/vnd.github+json" "$@"; }
jget() { python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get(sys.argv[1]) or "")' "$1"; }
id=$(api "https://api.github.com/repos/$REPO/releases/tags/$TAG" | jget id)
if [ -z "$id" ]; then
  body=$(python3 -c 'import json,sys; print(json.dumps({"tag_name":sys.argv[1],"target_commitish":"main","name":"Eagle Live update feed","prerelease":True,"make_latest":"false","body":"The signed feed the Eagle Live app updates itself from (scripts/publish-update.sh). Not an install download."}))' "$TAG")
  id=$(api -X POST "https://api.github.com/repos/$REPO/releases" -d "$body" | jget id)
  [ -n "$id" ] || { echo "FAIL: create release $TAG"; exit 7; }
fi
upload() {   # <file> <asset name> <content type>: replace the asset of that name
  local old url
  old=$(api "https://api.github.com/repos/$REPO/releases/$id/assets?per_page=100" | python3 -c 'import json,sys; print(next((str(a["id"]) for a in json.load(sys.stdin) if a["name"]==sys.argv[1]), ""))' "$2")
  [ -n "$old" ] && api -X DELETE "https://api.github.com/repos/$REPO/releases/assets/$old" >/dev/null
  url=$(api -X POST -H "Content-Type: $3" --data-binary "@$1" "https://uploads.github.com/repos/$REPO/releases/$id/assets?name=$2" | jget browser_download_url)
  [ -n "$url" ] || { echo "FAIL: upload $2"; exit 7; }
}
upload "$out" eagle-live.exe application/vnd.microsoft.portable-executable
upload "$work/latest.json" latest.json application/json
back=$(curl -sfL -m 30 "$FEED/latest.json" | jget version)
echo "feed    $FEED/latest.json -> $back"
lap publish "$p"; lap total "$t0"
[ "$back" = "$ver" ] || { echo "FAIL: readback says '$back', expected $ver"; exit 7; }
