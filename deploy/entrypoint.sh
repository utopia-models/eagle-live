#!/bin/sh
# One container, two processes: the server, and the copilot when the copilot/ directory is in the image and a Kimi login is present.
# The server is PID 1's child; if it exits the container exits (the platform restarts it). Fix forward, no supervisor of its own.
set -e
cd /app
if [ -f /app/copilot/run.py ] && [ -d "${KIMI_CODE_HOME:-/data/kimi}" ]; then
  python3 /app/copilot/run.py &
fi
exec python3 /app/server/eagle_live.py
