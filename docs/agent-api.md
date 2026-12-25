# Eagle Live agent API (spec 002)

Every fleet agent (Eagle, Thoth, any other) makes the same writes with the same credential. A refusal between agents is a bug.

**Credential:** `/etc/eagle-live/write-secret`, group `fleet-eagle-live-write` (members: eagle, upwork, kimi). Send it as `X-Eagle-Live-Write: <secret>`. Name yourself with `X-Eagle-Live-Agent: <name>`; every queue write logs it (`queue_write` in `events.jsonl`).

**Helper:** `eagle-live-say` prints `GET /state`; `eagle_live_gate._call(method, path, body, write=True)` for anything else.

**Moved:** the script, prompter, queue, take and cursor routes live in Universe now (fleet#18802); here every one answers 410 `{"moved_to": "universe"}`.

| Write | What it does |
|---|---|
| `POST /calls/start` · `/calls/transcript` · `/calls/card` · `/calls/ask` · `/calls/clear` · `/calls/reset` | run a call's screen |
| `POST /calls/brief` · `/calls/briefs` · `/calls/arm` · `/calls/mode` · `/calls/policy` | brief and arm the copilot |
| `POST /calls/postcall` · `/call/end` | the after-call panel |
| `POST /prep/generate` | build a call's prep |
| `POST /prep/event/{id}` | store a per-call prep pack built elsewhere (`prep/build.py --push`, fleet#18890) |
| `POST /session/note` · `/session/status` · `/session/plan` · `/session/block` | session panel |

Example:

```sh
curl -s -X POST http://127.0.0.1:18787/calls/clear \
  -H "X-Eagle-Live-Write: $TOKEN" -H "X-Eagle-Live-Agent: kimi"
```
