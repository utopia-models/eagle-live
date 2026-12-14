# Self-host Eagle Live

Run Eagle Live on your own machine with one command. The code is free (Apache-2.0); you bring your own speech-to-text and
model keys. Would you rather have us run it, set up and tailored to your calls? See **[utopiamodels.ai/eagle](https://utopiamodels.ai/eagle)**.

```bash
git clone https://github.com/utopia-models/eagle-live && cd eagle-live/self-host
./init.sh && docker compose up -d
```

Open <http://127.0.0.1:8786/>. Needs Docker with Compose v2.

## What `init.sh` does

- copies `.env.example` to `.env` (mode 0600). An existing `.env` is kept.
- generates `EAGLE_LIVE_TOKEN`, the bearer every POST to the display API needs. A value you already set is never replaced.

On first start the server also writes your **owner write token** to the data volume:

```bash
docker compose exec eagle-live cat /data/owner.token
docker compose exec eagle-live python3 /app/server/auth.py add alice --role write   # more users
```

## Your keys (bring your own)

Edit `.env`:

| what | variables | default |
|---|---|---|
| speech-to-text | `EAGLE_LIVE_STT` (`openai`, `local`, `off`), `EAGLE_LIVE_STT_API_KEY`, `EAGLE_LIVE_STT_URL` | `openai`, any OpenAI-compatible endpoint (OpenAI, Groq) |
| model (mock interviewer, debrief, Prep packs) | `EAGLE_LIVE_LLM` (`anthropic`, `openai`, `cli`, `off`), `EAGLE_LIVE_LLM_API_KEY`, `EAGLE_LIVE_LLM_MODEL`, `EAGLE_LIVE_LLM_URL` | `anthropic`, `claude-sonnet-5-5` |

No key means the server still runs: the overlay, teleprompter, transcript and API all work, and only practice answers
and the mock interviewer report that no key is set (`GET /llm` shows what is in force; it never shows the key).
For speech-to-text with no key at all, set `WITH_LOCAL_STT=1` and `EAGLE_LIVE_STT=local` in `.env`, then
`docker compose build`. That bundles faster-whisper into the image (about 1 GB more).

`.env.example` lists **every** variable the server reads, grouped and commented. A commented line keeps the default.

## Check it is up

```bash
curl -s 127.0.0.1:8786/health                       # {"ok": true, ...}
OWNER=$(docker compose exec -T eagle-live cat /data/owner.token)     # opening a call needs a user write token
TOKEN=$(grep ^EAGLE_LIVE_TOKEN= .env | cut -d= -f2)                    # the display API's shared bearer
curl -s 127.0.0.1:8786/calls/start -H "Authorization: Bearer $OWNER" -H 'Content-Type: application/json' -d '{"title":"test"}'
curl -s 127.0.0.1:8786/lines       -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"ch":"them","text":"What is your rate?"}'
curl -s 127.0.0.1:8786/bullets     -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"bullets":["It works."]}'
```

## Agent Eagle

Agent Eagle ships inside Eagle Live; it is not a separate module. It is any MCP-capable agent (Claude Code, for one)
driving this server through `connectors/mcp/eagle_live_mcp.py`. See [`AGENTS.md`](../AGENTS.md) and the main README:

```bash
claude mcp add eagle-live -e EAGLE_LIVE_URL=http://127.0.0.1:8786 -e EAGLE_LIVE_TOKEN=<your token> \
  -- python3 /path/to/eagle-live/connectors/mcp/eagle_live_mcp.py
```

The `Agent Eagle` block in `.env.example` (agents folder, session plan, desks) is optional.

## Resource kit

Prep packs can read interview-prep entries from your own fork of the resource kit: set `EAGLE_LIVE_KIT_MAP` (its
`map.yaml`) or `EAGLE_LIVE_KIT_JSON` and mount the file into the container. See the resource kit's `FORK.md`.

## Ports, data, updates

- **Port:** `EAGLE_LIVE_PUBLISH` (default `127.0.0.1:8786`, this machine only). Use `0.0.0.0:8786` to reach it from your
  network, and put TLS in front (Caddy, Cloudflare Tunnel) before you expose it to the internet.
- **Data:** everything (scripts, calls, tokens) is in the `eagle-live-data` volume at `/data`. `docker compose down` keeps it;
  `docker compose down -v` deletes it.
- **Update:** `git pull && docker compose up -d --build`.
- **The desktop app** (Windows/macOS overlay, hidden from screen capture) and the phone app connect to this server's URL; see `app/` and `mobile/`.

Not in this module: the multi-tenant gateway (`server/gateway.py`, for hosting many people) and the LiveKit media server
(set `EAGLE_LIVE_MEDIA=livekit` with your own LiveKit URL and key pair to use one).
