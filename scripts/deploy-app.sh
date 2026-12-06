#!/usr/bin/env bash
# Build the Vizier desktop app from utopia-models/vizier, sign it, and put it on ETH, timed per phase (knowledge#12581:
# the whole thing under 3 min; on 2026-11-11 it took 20 min, because the release profile re-ran fat LTO over every
# dependency on a box at load ~100 and rustc got 6% of a core inside user.slice).
#
#   bash deploy-app.sh [--ref <git ref>]   build -> sign -> copy -> swap + relaunch on ETH  (ref default origin/main)
#   bash deploy-app.sh --stage             build -> sign -> copy to C:\Users\Public\vizier\vizier.new.exe; app untouched
#   exit 4 = built and signed, ETH not reachable (nothing copied) · exit 5 = the smoke test failed (nothing copied)
#   bash deploy-app.sh --selftest          after the swap, run `vizier.exe --selftest`: print selftest.txt (key latency on
#                                          the laptop's own WebView2, display affinity, mic) and fetch selftest.png
#
# Lives in utopia-models/vizier scripts/deploy-app.sh (moved from Ra's untracked ~/.local/share/vizier/deploy-config).
# Run as user eagle on Ra: `bash /home/eagle/.local/share/vizier/repo/scripts/deploy-app.sh --selftest` (that checkout is
# gitops' copy of main). eagle holds the Rust toolchain (~/.cargo, ~/.rustup, cargo-xwin), ~/.local/llvm-shim (clang-cl,
# lld-link, llvm-lib, llvm-rc, osslsigncode: symlinks into the LLVM 21 debs unpacked under ~/.local/llvm, no system
# install), the warm target dir and `ssh eth`. Secrets are read through ~/.claude/scripts/infisical-get.sh.
# Only a change under app/src, app/capabilities, app/build.rs or tauri.conf.json needs this: app/ui is served by the
# vizier server (GET /ui/app.html) and goes live on merge with no rebuild.
# - Source: a build checkout at $VIZIER_APP_SRC (~/.cache/vizier-app-src), cloned on first use, detached at the ref.
#   Its path never changes, so cargo's incremental state stays warm between deploys.
# - Build: `VIZIER_PROFILE=fast app/build.sh` (no LTO: only the app crate recompiles), inside a transient top-level
#   cgroup slice beside live.slice/voice.slice, where it competes as one peer of all of user.slice. Measured warm at load
#   ~120: 20.1 s in the slice, 187.9 s in user.slice.
# - Sign: the repo's scripts/sign.sh with the release key (Infisical fleet-infra VIZIER_CODESIGN_PFX_B64/_PASSWORD), so
#   ETH keeps running a binary whose Get-AuthenticodeSignature is Valid. No osslsigncode or key -> ships unsigned, says so.
# - Swap: the replaced exe is kept as vizier-prev.exe (rollback = copy it back). vizier.json (server URLs) beside the
#   exe is left alone; if it is missing it is copied from staged\.
# 🔴 Never swaps while a take is recording: the brain's /health names it, and the swap is refused (exit 3).
set -uo pipefail
mode=deploy; selftest=0; ref=origin/main
while [ $# -gt 0 ]; do case "$1" in
  --stage) mode=stage ;; --selftest) selftest=1 ;; --ref) ref=${2:?--ref needs a value}; shift ;;
  *) echo "usage: $0 [--stage] [--selftest] [--ref <git ref>]" >&2; exit 2 ;; esac; shift; done
SRC="${VIZIER_APP_SRC:-$HOME/.cache/vizier-app-src}"
# novaserver has no system LLVM 21 libs: the copies beside the debs (libLLVM, libclang-cpp, libxml2.so.16) are found here.
export LD_LIBRARY_PATH="$HOME/.local/llvm/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export PATH="$HOME/.local/llvm-shim:$HOME/.cargo/bin:$PATH" CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$HOME/.cache/vizier-app-target}"
EXE="$CARGO_TARGET_DIR/x86_64-pc-windows-msvc/fast/vizier.exe"
# The display server (:18787) holds the take state since knowledge#12990; :8786 was the old brain (knowledge#15077).
HEALTH="${VIZIER_HEALTH:-http://127.0.0.1:18787/health}"
t0=$(date +%s.%N); lap() { awk -v n="$1" -v a="$2" -v b="$(date +%s.%N)" 'BEGIN { printf "%-8s %6.1f s\n", n, b - a }'; }
# Take state lives on Ra (the display server binds 127.0.0.1 there). On novaserver the same URL is read over ssh to Ra; if
# neither answers the state is UNKNOWN and the swap is refused (VIZIER_FORCE=1 overrides), never read as "not recording".
health_json() {
  local j; j=$(curl -s -m 3 "$HEALTH" 2>/dev/null); [ -n "$j" ] && { echo "$j"; return; }
  ssh -o BatchMode=yes -o ConnectTimeout=6 "${VIZIER_HEALTH_HOST:-eagle@100.127.249.81}" "curl -s -m 3 $HEALTH" 2>/dev/null
}
recording() { health_json | python3 -c 'import json,sys; h=json.load(sys.stdin); v=h.get("vsl") or {}; print(h.get("recording") or (("vsl " + str(v.get("name") or "take")) if v.get("on") or v.get("actual") else ""))' 2>/dev/null || { [ "${VIZIER_FORCE:-0}" = 1 ] || echo "unknown (take state unreadable)"; }; }
if [ "$mode" = deploy ] && r=$(recording) && [ -n "$r" ]; then echo "REFUSED: take $r is recording; nothing built or swapped (use --stage)"; exit 3; fi

s=$(date +%s.%N)
[ -d "$SRC/.git" ] || git clone -q --filter=blob:none https://github.com/utopia-models/vizier "$SRC" || { echo "FAIL: clone"; exit 1; }
git -C "$SRC" fetch -q origin && git -C "$SRC" checkout -q --detach "$ref" || { echo "FAIL: checkout $ref"; exit 1; }
echo "source  $(git -C "$SRC" log -1 --format='%h %s' | cut -c1-90)"
lap source "$s"

b=$(date +%s.%N)
build=(env VIZIER_PROFILE=fast bash "$SRC/app/build.sh")
if [ "${VIZIER_BUILD_SLICE:-1}" = 1 ] && sudo -n true 2>/dev/null; then   # VIZIER_BUILD_SLICE=0: build in place (a comparison)
  build=(sudo -n systemd-run --quiet --wait --pipe --collect --slice=vizier-build.slice --uid="$(id -u)" --gid="$(id -g)"
         -p MemoryMax=4G -p CPUQuota=400% -p WorkingDirectory="$SRC" -E HOME="$HOME" -E PATH="$PATH" -E CARGO_TARGET_DIR="$CARGO_TARGET_DIR"
         -E LD_LIBRARY_PATH="$LD_LIBRARY_PATH" -E VIZIER_PROFILE=fast -E FLEET_NOTIFY=off /bin/bash "$SRC/app/build.sh")
fi
log=$(mktemp); "${build[@]}" >"$log" 2>&1; rc=$?
grep -E '^error|Compiling vizier|Finished' "$log"; [ "$rc" = 0 ] || tail -5 "$log"; rm -f "$log"
[ "$rc" = 0 ] && [ -f "$EXE" ] || { echo "FAIL: build (exit $rc)"; exit 1; }
lap build "$b"

g=$(date +%s.%N); out="$EXE"; signed=no
if command -v osslsigncode >/dev/null; then
  getk() { bash "$HOME/.claude/scripts/infisical-get.sh" fleet-infra "$1" prod 2>/dev/null; }
  pfx=$(getk VIZIER_CODESIGN_PFX_B64); pw=$(getk VIZIER_CODESIGN_PFX_PASSWORD)
  if [ ${#pfx} -gt 100 ] && [ -n "$pw" ]; then
    out="${EXE%.exe}.signed.exe"; rm -f "$out"   # osslsigncode refuses to overwrite: every deploy after the first shipped unsigned
    VIZIER_CODESIGN_PFX_B64="$pfx" VIZIER_CODESIGN_PFX_PASSWORD="$pw" bash "$SRC/scripts/sign.sh" "$EXE" "$out" >/dev/null 2>&1 \
      && signed=yes || { echo "WARN: signing failed; shipping unsigned"; out="$EXE"; }
  fi
  unset pfx pw
fi
lap "sign=$signed" "$g"

# Smoke gate (utopia-models/vizier scripts/smoke/smoke.py; Tyler 2026-11-15, "so many bugs"): the signed exe runs on ETH
# with --smoke beside the user's own Vizier and is driven with real keys and wheel (every tab incl. TYLER SCRIPT and EAGLE SCRIPT, every list to
# its bottom with the selection on screen, every SETTINGS row, Alt+E/M/V/R with a dry VSL switch, the talk join in room
# vizier-smoke, the mic measured). Nothing is copied or swapped unless every step passes. VIZIER_SMOKE=0 skips it.
if [ "${VIZIER_SMOKE:-1}" = 1 ]; then
  m=$(date +%s.%N)
  getk() { bash "$HOME/.claude/scripts/infisical-get.sh" fleet-infra "$1" prod 2>/dev/null; }
  script="$SRC/scripts/smoke/sample-script.md"
  LIVEKIT_API_KEY=$(getk RA_LIVEKIT_API_KEY) LIVEKIT_API_SECRET=$(getk RA_LIVEKIT_API_SECRET) \
    "$HOME/.cache/vizier-venv/bin/python" "$SRC/scripts/smoke/smoke.py" --exe "$out" --host eth --script "$script" \
    --out "${TMPDIR:-/tmp}/vizier-smoke" --talk-url ws://127.0.0.1:17880 2>&1 | grep -v -E 'CLIXML|^<Objs|page log' | tail -45
  rc=${PIPESTATUS[0]}; lap smoke "$m"
  [ "$rc" = 0 ] || { echo "REFUSED: smoke test failed (screenshots ${TMPDIR:-/tmp}/vizier-smoke); nothing staged or swapped"; exit 5; }
fi

c=$(date +%s.%N)
# ETH asleep/offline: say so in 8 s instead of a 2+ min scp hang (measured 2026-11-12: built + signed, then scp timed out)
timeout 15 ssh -o ConnectTimeout=8 -o BatchMode=yes eth 'echo ok' >/dev/null 2>&1 || { lap total "$t0"; echo "ETH OFFLINE: built + signed $out, not copied"; exit 4; }
scp -q "$out" eth:C:/Users/Public/vizier/vizier.new.exe || { echo "FAIL: copy to eth"; exit 1; }
lap copy "$c"
if [ "$mode" = stage ]; then lap total "$t0"; echo "staged C:\\Users\\Public\\vizier\\vizier.new.exe ($(stat -c %s "$out") bytes); the running app is untouched"; exit 0; fi

if r=$(recording) && [ -n "$r" ]; then echo "REFUSED: take $r started recording during the build; staged only"; lap total "$t0"; exit 3; fi
w=$(date +%s.%N)
swap=$(mktemp --suffix=.ps1); cat >"$swap" <<'PS1'
$d = 'C:\Users\Public\vizier'
Stop-Process -Name vizier -ErrorAction SilentlyContinue; Start-Sleep -Milliseconds 400
Copy-Item -Force "$d\vizier.exe" "$d\vizier-prev.exe"
Move-Item -Force "$d\vizier.new.exe" "$d\vizier.exe"
if (-not (Test-Path "$d\vizier.json") -and (Test-Path "$d\staged\vizier.json")) { Copy-Item "$d\staged\vizier.json" "$d\" }
Start-ScheduledTask vizier-app; Start-Sleep 2
"running pid $((Get-Process vizier | Select-Object -First 1).Id), signature $((Get-AuthenticodeSignature "$d\vizier.exe").Status)"
PS1
scp -q "$swap" eth:C:/Users/Public/vizier/swap.ps1 && rm -f "$swap" &&
  ssh eth 'powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\Public\vizier\swap.ps1' || { echo "FAIL: swap/relaunch on eth"; exit 1; }
lap swap "$w"
lap total "$t0"

if [ "$selftest" = 1 ]; then
  ssh eth 'powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\Public\vizier\launch.ps1 -Arg --selftest' && sleep 12
  ssh eth 'type C:\Users\Public\vizier\selftest.txt' || echo "FAIL: no selftest.txt"
  scp -q eth:C:/Users/Public/vizier/selftest.png "${TMPDIR:-/tmp}/vizier-selftest.png" &&
    echo "picture: ${TMPDIR:-/tmp}/vizier-selftest.png (WebView2 CapturePreview; the window itself is capture-excluded)"
  ssh eth 'powershell -NoProfile -ExecutionPolicy Bypass -File C:\Users\Public\vizier\launch.ps1'
fi
