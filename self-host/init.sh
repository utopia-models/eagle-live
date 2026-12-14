#!/bin/sh
# Eagle Live self-host: make .env from .env.example and generate its secrets. Safe to re-run: an existing .env is kept,
# only empty secrets are filled. Then: docker compose up
set -eu
cd "$(dirname "$0")"

gen() { if command -v openssl >/dev/null 2>&1; then openssl rand -hex 32; else head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n'; fi; }

if [ ! -f .env ]; then
  cp .env.example .env
  chmod 600 .env
  echo "made .env from .env.example"
fi

# fill KEY= (empty) with a generated value; a value you already set is never touched
fill() {
  if grep -q "^$1=$" .env; then
    v="$(gen)"
    tmp="$(mktemp)"; sed "s|^$1=$|$1=$v|" .env > "$tmp" && cat "$tmp" > .env && rm -f "$tmp"
    echo "generated $1"
  fi
}
fill EAGLE_LIVE_TOKEN

mkdir -p kit
echo
echo "Next:"
echo "  1. put your own keys in .env: EAGLE_LIVE_STT_API_KEY (speech-to-text) and EAGLE_LIVE_LLM_API_KEY (model)"
echo "  2. docker compose up -d   then open http://127.0.0.1:8786/"
echo "  3. your owner write token: docker compose exec eagle-live cat /data/owner.token"
