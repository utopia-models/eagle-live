#!/usr/bin/env bash
# Build /home/kimi/.kimi-code-copilot: a zero-tool, zero-skill Kimi home for thoth-copilot.service.
# Symlinks the existing OAuth files (never copies secrets, never writes an API key).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
dst="${1:-/home/kimi/.kimi-code-copilot}"
src="${KIMI_MAIN_HOME:-/home/kimi/.kimi-code}"
install -d -m 700 -o kimi -g kimi "$dst" "$dst/skills" /home/kimi/work/copilot-work
install -m 600 -o kimi -g kimi "$here/config.toml" "$dst/config.toml"
install -m 600 -o kimi -g kimi "$here/SYSTEM.md" "$dst/SYSTEM.md"
for f in credentials oauth device_id; do
  [ -e "$src/$f" ] || { echo "missing $src/$f" >&2; exit 1; }
  ln -sfn "$src/$f" "$dst/$f"
done
chown -h kimi:kimi "$dst/credentials" "$dst/oauth" "$dst/device_id"
echo "copilot home ready at $dst"
