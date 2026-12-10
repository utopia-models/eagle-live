#!/usr/bin/env bash
# deploy-app.sh: build the Vizier desktop app (vizier.exe) from a git ref, sign it, and, when a Windows machine is
# configured, smoke-test it there, copy it over and swap + relaunch it, timed per phase.
#
#   bash scripts/deploy-app.sh [--config FILE] [--target SSH_DEST] [--ref <git ref>] [--stage] [--selftest] [--print-config]
#     (no target)   standalone: build -> sign -> print the exe path; nothing is copied anywhere (exit 0)
#     --target      the Windows machine's ssh destination (`host`, `user@host` or a ~/.ssh/config alias); with it:
#                   build -> sign -> smoke -> copy -> swap + relaunch
#     --stage       build -> sign -> copy to <dir>\vizier.new.exe; the running app is untouched
#     --selftest    after the swap, run `vizier.exe --selftest`, print selftest.txt and fetch selftest.png
#     --print-config  print the settings in force (never a secret) and exit
#   exit 1 = build/copy/swap failed · 2 = usage · 3 = a take is recording (or its state is unreadable), nothing swapped
#   exit 4 = built and signed, target not reachable (nothing copied) · 5 = the smoke test failed (nothing copied)
#
# Every setting below comes from the environment or a config file (KEY=VALUE lines; a variable already set in the
# environment wins), read from --config, else $VIZIER_DEPLOY_CONFIG, else ${XDG_CONFIG_HOME:-~/.config}/vizier/deploy.env
# if present. See examples/deploy/deploy.env.example. Nothing in this script names a particular host, user or vault: a
# hosted deployment (e.g. Utopia's own, tenant 1) keeps its values in its own private config file.
#
#   VIZIER_DEPLOY_TARGET   ssh destination of the Windows machine; empty = standalone (build + sign only)
#   VIZIER_DEPLOY_DIR      the app's folder on that machine (default C:/Users/Public/vizier)
#   VIZIER_DEPLOY_TASK     the Scheduled Task that launches the app after a swap (default vizier-app)
#   VIZIER_REPO_URL        where the source is cloned from (default https://github.com/utopia-models/vizier)
#   VIZIER_APP_SRC         the build checkout (default ~/.cache/vizier-app-src); its path never changes, so cargo's
#                          incremental state stays warm between deploys
#   CARGO_TARGET_DIR       default ~/.cache/vizier-app-target
#   VIZIER_LLVM_HOME       an unpacked LLVM whose usr/lib/x86_64-linux-gnu holds libLLVM (added to LD_LIBRARY_PATH if it
#                          exists; default ~/.local/llvm). VIZIER_LLVM_SHIM: a bin dir of clang-cl/lld-link/llvm-rc/
#                          osslsigncode put first on PATH if it exists (default ~/.local/llvm-shim). With a system LLVM
#                          (scripts/setup-xwin.sh) neither is needed.
#   VIZIER_HEALTH          the Vizier server's /health, read for "is a take recording" before a swap
#                          (default http://127.0.0.1:${VIZIER_PORT:-8786}/health; `off` = no check)
#   VIZIER_HEALTH_HOST     if /health does not answer here, read it over ssh on this host (default: none)
#   VIZIER_CODESIGN_PFX_B64 / VIZIER_CODESIGN_PFX_PASSWORD   the signing key; or
#   VIZIER_SECRET_CMD      a command that prints one secret, `{name}` replaced by the secret's name (any vault CLI)
#   VIZIER_SMOKE           1 = run scripts/smoke/smoke.py on the target before copying (default 1 when a target is set)
#   VIZIER_SMOKE_PY        the Python for the smoke test (default ~/.cache/vizier-venv/bin/python if present, else python3)
#   VIZIER_BUILD_SLICE     1 = build in a transient systemd slice when passwordless sudo exists (default 1)
#   VIZIER_FORCE           1 = swap even if the take state cannot be read
#
# Only a change under app/src, app/capabilities, app/build.rs or tauri.conf.json needs this: app/ui is served by the
# vizier server (GET /ui/app.html) and goes live on merge with no rebuild.
# - Build: `VIZIER_PROFILE=fast app/build.sh` (no LTO: only the app crate recompiles), inside a transient top-level
#   cgroup slice where it competes as one peer of all of user.slice (knowledge#12581: 20.1 s in the slice, 187.9 s in
#   user.slice at load ~120).
# - Sign: scripts/sign.sh with the key above. No osslsigncode or no key -> ships unsigned, and says so.
# - Swap: the replaced exe is kept as vizier-prev.exe (rollback = copy it back). vizier.json (server URLs) beside the
#   exe is left alone; if it is missing it is copied from staged\.
# 🔴 Never swaps while a take is recording: /health names it, and the swap is refused (exit 3).
set -uo pipefail
usage="usage: $0 [--config FILE] [--target SSH_DEST] [--ref <git ref>] [--stage] [--selftest] [--print-config]"
mode=deploy; selftest=0; ref=origin/main; cfg=""; target_arg=""; target_set=0; print_cfg=0
while [ $# -gt 0 ]; do case "$1" in
  --stage) mode=stage ;; --selftest) selftest=1 ;; --print-config) print_cfg=1 ;;
  --ref) ref=${2:?--ref needs a value}; shift ;;
  --config) cfg=${2:?--config needs a file}; shift ;;
  --target) target_arg=${2-}; target_set=1; shift ;;
  *) echo "$usage" >&2; exit 2 ;; esac; shift; done

# Config: KEY=VALUE lines, `#` comments, optional quotes, a leading ~ expanded; the environment wins. Never sourced (a
# config file cannot run code).
cfg="${cfg:-${VIZIER_DEPLOY_CONFIG:-}}"
if [ -z "$cfg" ] && [ -f "${XDG_CONFIG_HOME:-$HOME/.config}/vizier/deploy.env" ]; then cfg="${XDG_CONFIG_HOME:-$HOME/.config}/vizier/deploy.env"; fi
if [ -n "$cfg" ]; then
  [ -f "$cfg" ] || { echo "FAIL: config $cfg not found" >&2; exit 2; }
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line#"${line%%[![:space:]]*}"}"; line="${line#export }"
    [[ "$line" =~ ^([A-Z_][A-Z0-9_]*)=(.*)$ ]] || continue
    k="${BASH_REMATCH[1]}"; v="${BASH_REMATCH[2]}"
    case "$v" in \"*\") v="${v:1:${#v}-2}" ;; \'*\') v="${v:1:${#v}-2}" ;; *) v="${v%%[[:space:]]#*}"; v="${v%"${v##*[![:space:]]}"}" ;; esac
    case "$v" in "~") v="$HOME" ;; "~/"*) v="$HOME/${v#\~/}" ;; esac
    [ -n "${!k+x}" ] || export "$k=$v"
  done <"$cfg"
fi
[ "$target_set" = 1 ] && VIZIER_DEPLOY_TARGET="$target_arg"
TARGET="${VIZIER_DEPLOY_TARGET:-}"
DIR="${VIZIER_DEPLOY_DIR:-C:/Users/Public/vizier}"; DIR="${DIR%/}"; WDIR="${DIR//\//\\}"
TASK="${VIZIER_DEPLOY_TASK:-vizier-app}"
REPO_URL="${VIZIER_REPO_URL:-https://github.com/utopia-models/vizier}"
SRC="${VIZIER_APP_SRC:-$HOME/.cache/vizier-app-src}"
HEALTH="${VIZIER_HEALTH:-http://127.0.0.1:${VIZIER_PORT:-8786}/health}"
HEALTH_HOST="${VIZIER_HEALTH_HOST:-}"
LLVM_HOME="${VIZIER_LLVM_HOME:-$HOME/.local/llvm}"; LLVM_SHIM="${VIZIER_LLVM_SHIM:-$HOME/.local/llvm-shim}"
SMOKE="${VIZIER_SMOKE:-$([ -n "$TARGET" ] && echo 1 || echo 0)}"
SMOKE_PY="${VIZIER_SMOKE_PY:-}"
[ -n "$SMOKE_PY" ] || { [ -x "$HOME/.cache/vizier-venv/bin/python" ] && SMOKE_PY="$HOME/.cache/vizier-venv/bin/python" || SMOKE_PY=python3; }
export CARGO_TARGET_DIR="${CARGO_TARGET_DIR:-$HOME/.cache/vizier-app-target}"
[ -d "$LLVM_HOME/usr/lib/x86_64-linux-gnu" ] && export LD_LIBRARY_PATH="$LLVM_HOME/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
[ -d "$LLVM_SHIM" ] && PATH="$LLVM_SHIM:$PATH"
[ -d "$HOME/.cargo/bin" ] && PATH="$HOME/.cargo/bin:$PATH"
export PATH
EXE="$CARGO_TARGET_DIR/x86_64-pc-windows-msvc/fast/vizier.exe"
if [ -n "${VIZIER_CODESIGN_PFX_B64:-}" ]; then keysrc=env; elif [ -n "${VIZIER_SECRET_CMD:-}" ]; then keysrc=secret-cmd; else keysrc=none; fi

if [ "$print_cfg" = 1 ]; then
  printf '%-8s %s\n' config "${cfg:-none}" target "${TARGET:-none (standalone: build + sign only)}" dir "$DIR" task "$TASK" \
    repo "$REPO_URL" src "$SRC" exe "$EXE" health "$HEALTH" health@ "${HEALTH_HOST:-none}" sign-key "$keysrc" smoke "$SMOKE"
  exit 0
fi
if [ -z "$TARGET" ] && [ "$mode" = stage ]; then echo "FAIL: --stage needs a target (--target or VIZIER_DEPLOY_TARGET)" >&2; exit 2; fi
if [ -z "$TARGET" ] && [ "$selftest" = 1 ]; then echo "FAIL: --selftest needs a target (--target or VIZIER_DEPLOY_TARGET)" >&2; exit 2; fi

t0=$(date +%s.%N); lap() { awk -v n="$1" -v a="$2" -v b="$(date +%s.%N)" 'BEGIN { printf "%-8s %6.1f s\n", n, b - a }'; }
# Take state: /health here, else over ssh on VIZIER_HEALTH_HOST. If neither answers the state is UNKNOWN and the swap is
# refused (VIZIER_FORCE=1 overrides), never read as "not recording".
health_json() {
  local j; j=$(curl -s -m 3 "$HEALTH" 2>/dev/null); [ -n "$j" ] && { echo "$j"; return; }
  [ -n "$HEALTH_HOST" ] && ssh -o BatchMode=yes -o ConnectTimeout=6 "$HEALTH_HOST" "curl -s -m 3 $HEALTH" 2>/dev/null
}
recording() {
  [ "$HEALTH" = off ] && return 0
  health_json | python3 -c 'import json,sys; h=json.load(sys.stdin); v=h.get("vsl") or {}; print(h.get("recording") or (("vsl " + str(v.get("name") or "take")) if v.get("on") or v.get("actual") else ""))' 2>/dev/null || { [ "${VIZIER_FORCE:-0}" = 1 ] || echo "unknown (take state unreadable)"; }
}
if [ -n "$TARGET" ] && [ "$mode" = deploy ] && r=$(recording) && [ -n "$r" ]; then echo "REFUSED: take $r is recording; nothing built or swapped (use --stage)"; exit 3; fi

s=$(date +%s.%N)
[ -d "$SRC/.git" ] || git clone -q --filter=blob:none "$REPO_URL" "$SRC" || { echo "FAIL: clone $REPO_URL"; exit 1; }
git -C "$SRC" fetch -q origin && git -C "$SRC" checkout -q --detach "$ref" || { echo "FAIL: checkout $ref"; exit 1; }
echo "source  $(git -C "$SRC" log -1 --format='%h %s' | cut -c1-90)"
lap source "$s"

b=$(date +%s.%N)
build=(env VIZIER_PROFILE=fast bash "$SRC/app/build.sh")
if [ "${VIZIER_BUILD_SLICE:-1}" = 1 ] && command -v systemd-run >/dev/null && sudo -n true 2>/dev/null; then   # 0: build in place
  build=(sudo -n systemd-run --quiet --wait --pipe --collect --slice=vizier-build.slice --uid="$(id -u)" --gid="$(id -g)"
         -p MemoryMax=4G -p CPUQuota=400% -p WorkingDirectory="$SRC" -E HOME="$HOME" -E PATH="$PATH" -E CARGO_TARGET_DIR="$CARGO_TARGET_DIR"
         -E LD_LIBRARY_PATH="${LD_LIBRARY_PATH:-}" -E VIZIER_PROFILE=fast -E FLEET_NOTIFY=off /bin/bash "$SRC/app/build.sh")
fi
log=$(mktemp); "${build[@]}" >"$log" 2>&1; rc=$?
grep -E '^error|Compiling vizier|Finished' "$log"; [ "$rc" = 0 ] || tail -5 "$log"; rm -f "$log"
[ "$rc" = 0 ] && [ -f "$EXE" ] || { echo "FAIL: build (exit $rc)"; exit 1; }
lap build "$b"

g=$(date +%s.%N); out="$EXE"; signed=no
getk() {  # one secret: the environment first, then VIZIER_SECRET_CMD with {name} replaced
  local n="$1"; [ -n "${!n:-}" ] && { printf '%s' "${!n}"; return; }
  [ -n "${VIZIER_SECRET_CMD:-}" ] && bash -c "${VIZIER_SECRET_CMD//\{name\}/$n}" 2>/dev/null
}
if command -v osslsigncode >/dev/null; then
  pfx=$(getk VIZIER_CODESIGN_PFX_B64); pw=$(getk VIZIER_CODESIGN_PFX_PASSWORD)
  if [ ${#pfx} -gt 100 ] && [ -n "$pw" ]; then
    out="${EXE%.exe}.signed.exe"; rm -f "$out"   # osslsigncode refuses to overwrite
    VIZIER_CODESIGN_PFX_B64="$pfx" VIZIER_CODESIGN_PFX_PASSWORD="$pw" bash "$SRC/scripts/sign.sh" "$EXE" "$out" >/dev/null 2>&1 \
      && signed=yes || { echo "WARN: signing failed; shipping unsigned"; out="$EXE"; }
  else echo "WARN: no signing key (VIZIER_CODESIGN_PFX_B64 / VIZIER_SECRET_CMD); unsigned"; fi
  unset pfx pw
else echo "WARN: no osslsigncode on PATH; unsigned"; fi
lap "sign=$signed" "$g"

if [ -z "$TARGET" ]; then
  lap total "$t0"
  echo "BUILT $out (signed=$signed, $(stat -c %s "$out") bytes); no deploy target, nothing copied."
  echo "Run it on Windows, or set VIZIER_DEPLOY_TARGET / --target <ssh host> to copy, swap and relaunch it there."
  exit 0
fi

# Smoke gate (scripts/smoke/smoke.py; Tyler 2026-11-15, "so many bugs"): the signed exe runs on the target with --smoke
# beside the user's own Vizier and is driven with real keys and wheel. Nothing is copied or swapped unless every step
# passes. VIZIER_SMOKE=0 skips it.
if [ "$SMOKE" = 1 ]; then
  m=$(date +%s.%N)
  "$SMOKE_PY" "$SRC/scripts/smoke/smoke.py" --exe "$out" --host "$TARGET" --script "$SRC/scripts/smoke/sample-script.md" \
    --out "${TMPDIR:-/tmp}/vizier-smoke" 2>&1 | grep -v -E 'CLIXML|^<Objs|page log' | tail -45
  rc=${PIPESTATUS[0]}; lap smoke "$m"
  [ "$rc" = 0 ] || { echo "REFUSED: smoke test failed (screenshots ${TMPDIR:-/tmp}/vizier-smoke); nothing staged or swapped"; exit 5; }
fi

c=$(date +%s.%N)
# Target asleep/offline: say so in 8 s instead of a 2+ min scp hang (measured 2026-11-12).
timeout 15 ssh -o ConnectTimeout=8 -o BatchMode=yes "$TARGET" 'echo ok' >/dev/null 2>&1 || { lap total "$t0"; echo "TARGET OFFLINE ($TARGET): built + signed $out, not copied"; exit 4; }
scp -q "$out" "$TARGET:$DIR/vizier.new.exe" || { echo "FAIL: copy to $TARGET"; exit 1; }
lap copy "$c"
if [ "$mode" = stage ]; then lap total "$t0"; echo "staged $WDIR\\vizier.new.exe on $TARGET ($(stat -c %s "$out") bytes); the running app is untouched"; exit 0; fi

if r=$(recording) && [ -n "$r" ]; then echo "REFUSED: take $r started recording during the build; staged only"; lap total "$t0"; exit 3; fi
w=$(date +%s.%N)
swap=$(mktemp --suffix=.ps1); cat >"$swap" <<PS1
\$d = '$WDIR'
Stop-Process -Name vizier -ErrorAction SilentlyContinue; Start-Sleep -Milliseconds 400
Copy-Item -Force "\$d\\vizier.exe" "\$d\\vizier-prev.exe"
Move-Item -Force "\$d\\vizier.new.exe" "\$d\\vizier.exe"
if (-not (Test-Path "\$d\\vizier.json") -and (Test-Path "\$d\\staged\\vizier.json")) { Copy-Item "\$d\\staged\\vizier.json" "\$d\\" }
Start-ScheduledTask '$TASK'; Start-Sleep 2
"running pid \$((Get-Process vizier | Select-Object -First 1).Id), signature \$((Get-AuthenticodeSignature "\$d\\vizier.exe").Status)"
PS1
scp -q "$swap" "$TARGET:$DIR/swap.ps1" && rm -f "$swap" &&
  ssh "$TARGET" "powershell -NoProfile -ExecutionPolicy Bypass -File $WDIR\\swap.ps1" || { echo "FAIL: swap/relaunch on $TARGET"; exit 1; }
lap swap "$w"
lap total "$t0"

if [ "$selftest" = 1 ]; then
  ssh "$TARGET" "powershell -NoProfile -ExecutionPolicy Bypass -File $WDIR\\launch.ps1 -Arg --selftest" && sleep 12
  ssh "$TARGET" "type $WDIR\\selftest.txt" || echo "FAIL: no selftest.txt"
  scp -q "$TARGET:$DIR/selftest.png" "${TMPDIR:-/tmp}/vizier-selftest.png" &&
    echo "picture: ${TMPDIR:-/tmp}/vizier-selftest.png (WebView2 CapturePreview; the window itself is capture-excluded)"
  ssh "$TARGET" "powershell -NoProfile -ExecutionPolicy Bypass -File $WDIR\\launch.ps1"
fi
