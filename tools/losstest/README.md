# losstest

Proves the Eagle Live reading screen keeps working on bad Wi-Fi: arrow keys move the script at once, the screen never goes blank, the sync badge comes back after an outage.

Prior art: toxiproxy (https://github.com/Shopify/toxiproxy) for the model (a proxy in front of one port, named profiles of faults, switched live). Not run, because its toxicity is decided once per connection and cannot emulate per-chunk loss; `proxy.py` is a small asyncio version of the same idea.

## Run

```
tools/losstest/losstest run --target http://127.0.0.1:<port> --profile cairo-wifi
```

First run builds `tools/losstest/.venv` (aiohttp, playwright) and uses the Chrome in `~/.cache/ms-playwright` (or `LOSSTEST_CHROME=/path/to/chrome`).

The target needs 26+ scripts in its queue. Either seed it (`--seed-secret-file <file>` posts 40 scripts to `POST /queue`: only do that on a test server) or let the harness make its own:

```
losstest run --spawn-server <eagle-live checkout> --profile cairo-wifi     # throwaway seeded server on a free port, removed after
losstest serve --eagle-live-dir <checkout> --port 18786                    # a seeded test server you point --target at
```

Never aim `--seed-secret-file` at the live Eagle Live: it replaces the queue and the speaker script.

## What it does

1. Starts the proxy in front of `--target` with the profile, opens `<proxy>/ui/app.html` in headless Chrome, waits until the script text shows.
2. ArrowRight x20, ArrowLeft x5. Per press: ms from the keydown (captured in the page, before the app's handler) to the script rows' text changing in the DOM (`#p-tscript .row .v`).
3. Switches the proxy to `outage-30s`, ArrowRight x10, then waits for the link to return and for the sync badge (`#dot`, green = server answered in the last 3 s) to be green again within `--recover-s` (20).
4. Prints p50 / p95 / max and a pass/fail table. Exit 0 pass, 1 fail, 2 harness problem. `--json file` keeps the numbers.

Pass = every press under `--budget-ms` (50), the script text never empty after it first showed, no error state (`.msg.err`, "failed to fetch", "server unreachable" in the queue position), the outage presses still change the text, the badge recovers. The dim "server unreachable, retrying" line is counted and reported, not failed: it is the designed notice.

## Profiles (`proxy.py`)

| profile | what |
|---|---|
| cairo-wifi | 400 ms added round trip (200 ms each way, +-25% jitter). 40% of chunks lost = delivered late by a TCP-style retransmit timeout (1 s, doubling when lost again, cap 8 s), order kept. 2% of chunks reset the connection (RST). |
| outage-30s | nothing forwarded for 30 s (open connections freeze, new ones are held), then cairo-wifi quality. |
| clean | pass-through, to check the harness. |

`--seed N` fixes the proxy's random numbers so a run repeats.

The harness reads the page only; it never writes to the target unless you pass `--seed-secret-file`.
