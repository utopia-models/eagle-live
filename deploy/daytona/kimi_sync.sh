#!/usr/bin/env bash
# kimi_sync.sh: push the one Kimi Code login from Ra (kimi user, the only copy that refreshes it) into the Daytona sandbox
# every 5 min (kimi-sync.timer). The access token lives 15 min, so the sandbox copy never refreshes itself and the shared
# refresh token never rotates out from under Ra. Tyler 12-23: "we have one KIMI account... you log in."
set -euo pipefail
T=$(mktemp -d); trap 'rm -rf "$T" "$T.tgz"' EXIT
sudo -n tar -C /home/kimi/.kimi-code -chf - credentials oauth | tar -C "$T" -xf -
sudo -n cat /home/kimi/.kimi-code-copilot/config.toml > "$T/config.toml"
tar -C "$T" -czf "$T.tgz" . && chmod 600 "$T.tgz"
D="$(dirname "$0")"
python3 "$D/el_sandbox.py" put "$T.tgz" /tmp/kc.tgz
python3 "$D/el_sandbox.py" sh 'mkdir -p ~/.kimi-code && tar -C ~/.kimi-code -xzf /tmp/kc.tgz && rm -f /tmp/kc.tgz && chmod -R go-rwx ~/.kimi-code && echo synced'
