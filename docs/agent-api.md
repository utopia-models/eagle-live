# Eagle Live agent API (spec 002)

Every fleet agent (Eagle, Thoth, any other) makes the same writes with the same credential. A refusal between agents is a bug.

**Credential:** `/etc/eagle-live/write-secret`, group `fleet-eagle-live-write` (members: eagle, upwork, kimi). Send it as `X-Eagle-Live-Write: <secret>`. Name yourself with `X-Eagle-Live-Agent: <name>`; every queue write logs it (`queue_write` in `events.jsonl`).

**Helper:** `eagle-live-say FILE` (fleet `eagle/live-call/eagle-live-say`) replaces the speaker script; `eagle_live_gate._call(method, path, body, write=True)` for anything else.

**Pins:** a pin lasts 30 minutes. Any agent with the secret moves past one by sending `"force": true` on `POST /queue` or `POST /queue/go`; `POST /queue/pin {"id": null}` releases it.

| Write | What it does |
|---|---|
| `POST /queue` `{items:[{id,text,title,meta}], source, replace?, force?}` | load or update scripts |
| `POST /queue/go` `{id? \| step?, force?}` | put a script on screen |
| `POST /queue/pin` `{id \| null}` · `/queue/clear` · `/queue/order` · `/queue/mark` | pin, clear, order, mark |
| `POST /speaker-script` · `/speaker-script/undo` | replace or restore the live script |
| `POST /prompter/goto` · `/prompter/key` · `/prompter/position` · `/prompter/note` | move the prompter |
| `POST /calls/start` · `/calls/transcript` · `/calls/card` · `/calls/ask` · `/calls/clear` · `/calls/reset` | run a call's screen |
| `POST /calls/brief` · `/calls/briefs` · `/calls/arm` · `/calls/mode` · `/calls/policy` | brief and arm the copilot |
| `POST /calls/postcall` · `/call/end` | the after-call panel |
| `POST /prep/generate` | build a call's prep |
| `POST /take/arm` · `/take/start` · `/take/stop` | takes |
| `POST /session/note` · `/session/status` · `/session/plan` · `/session/block` | session panel |

Example:

```sh
curl -s -X POST http://127.0.0.1:18787/queue/go \
  -H "X-Eagle-Live-Write: $(cat /etc/eagle-live/write-secret)" -H "X-Eagle-Live-Agent: kimi" \
  -H 'Content-Type: application/json' -d '{"step": 1, "force": true}'
```
