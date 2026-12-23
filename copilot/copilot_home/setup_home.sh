#!/usr/bin/env bash
# Build $HOME/.kimi-code-copilot: a zero-tool, zero-skill Kimi home for thoth-copilot.service.
# Symlinks the existing OAuth files (never copies secrets, never writes an API key).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
dst="${1:-$HOME/.kimi-code-copilot}"
src="${KIMI_MAIN_HOME:-$HOME/.kimi-code}"
install -d -m 700 "$dst" "$dst/skills" "$HOME/work/copilot-work"
install -m 600 "$here/config.toml" "$dst/config.toml"
NAME="$("${PYTHON:-python3}" -I "$here/../private_profile.py" name 2>/dev/null || echo "the candidate")"
umask 077; sed "s/{NAME}/${NAME//\//\\/}/g" "$here/SYSTEM.md" > "$dst/SYSTEM.md.tmp" && mv -f "$dst/SYSTEM.md.tmp" "$dst/SYSTEM.md"
for f in credentials oauth device_id; do
  [ -e "$src/$f" ] || { echo "missing $src/$f" >&2; exit 1; }
  ln -sfn "$src/$f" "$dst/$f"
done
echo "copilot home ready at $dst"
