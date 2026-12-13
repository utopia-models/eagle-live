#!/usr/bin/env python3
"""losstest: prove the Eagle Live reading screen works on bad Wi-Fi.

  losstest run --target http://127.0.0.1:<port> --profile cairo-wifi
  losstest run --spawn-server <eagle-live checkout> --profile cairo-wifi     (starts a throwaway seeded server, removes it after)
  losstest serve --eagle-live-dir <checkout> --port 18786                    (a seeded test server on its own port, Ctrl-C to stop)

`run` puts a fault-injecting proxy (proxy.py) in front of the target, opens <proxy>/ui/app.html in headless Chrome, waits
for the script to show, presses ArrowRight 20 times and ArrowLeft 5 times, and measures key press -> script text changed
in the DOM. Then it switches the proxy to outage-30s, presses ArrowRight 10 more times, and checks the text still changes
(local), the screen never goes blank or shows an error, and the sync badge (#dot, green = server answered in the last 3 s)
is green again within --recover-s after the link returns. PASS = every press under --budget-ms (50) and never blank.
Exit 0 on pass, 1 on fail, 2 on a harness problem.

Prior art: toxiproxy (https://github.com/Shopify/toxiproxy), see proxy.py for what was copied and why it is not run.
"""
from __future__ import annotations

import argparse
import asyncio
import glob
import json
import os
import shutil
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from proxy import PROFILES, Proxy  # noqa: E402

SECRET = "losstest-secret"
N_SCRIPTS = 40


# ---------------------------------------------------------------- test server
def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def http(method: str, url: str, body: dict | None = None, secret: str | None = None, timeout: float = 10):
    h = {"Content-Type": "application/json"}
    if secret:
        h["X-Eagle-Live-Write"] = secret
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, headers=h, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def script_text(n: int) -> str:
    lines = "\n".join(f"Line {i} of script {n}: " + ("the quick brown fox " * 2).strip() for i in range(1, 7))
    return f"# Speaker script: loss test job {n}\n## [Reader] Intro {n}\n{lines}\n"


def seed(base: str, secret: str, n: int = N_SCRIPTS) -> None:
    items = [{"id": f"lt-{i}", "title": f"Loss test job {i}", "text": script_text(i)} for i in range(1, n + 1)]
    http("POST", base + "/queue", {"items": items, "source": "losstest"}, secret)
    http("POST", base + "/queue/go", {"step": 1})


def spawn_server(eagle_live_dir: Path, port: int) -> tuple[subprocess.Popen, Path]:
    tmp = Path(tempfile.mkdtemp(prefix="losstest-eagle-live-"))
    (tmp / "secret").write_text(SECRET + "\n")
    env = {k: v for k, v in os.environ.items() if not k.startswith("EAGLE_LIVE_")}
    env.update(EAGLE_LIVE_DATA=str(tmp / "data"), EAGLE_LIVE_SPEAKER_SCRIPT=str(tmp / "speaker-script.md"),
               EAGLE_LIVE_WRITE_SECRET_FILE=str(tmp / "secret"), EAGLE_LIVE_LOG=str(tmp / "events.jsonl"))
    p = subprocess.Popen([sys.executable, str(eagle_live_dir / "server" / "eagle_live.py"), "--host", "127.0.0.1", "--port", str(port)],
                         cwd=str(eagle_live_dir / "server"), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            http("GET", base + "/health", timeout=1)
            break
        except Exception:
            if p.poll() is not None:
                raise SystemExit("test server exited at start (is aiohttp installed? pip install -r server/requirements.txt)")
            time.sleep(0.1)
    else:
        p.kill()
        raise SystemExit("test server did not answer /health")
    seed(base, SECRET)
    return p, tmp


def stop_server(p: subprocess.Popen, tmp: Path) -> None:
    p.terminate()
    try:
        p.wait(5)
    except subprocess.TimeoutExpired:
        p.kill()
    shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- browser side
PAGE_JS = r"""
(() => {
  const lt = window.__lt = { pending: null, done: [], blank: 0, errs: [], stale: 0, dot: [], t0: performance.now(), had: false };
  lt.long = []; lt.keys = [];
  try { new PerformanceObserver(l => { for (const e of l.getEntries()) lt.long.push([e.startTime, e.duration]); }).observe({ type: 'longtask', buffered: true }); } catch (e) {}
  const rows = () => [...document.querySelectorAll('#p-tscript .row .v')].map(x => x.textContent).join('\n');
  window.__ltRows = rows;
  addEventListener('keydown', e => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
    lt.pending = { key: e.key, t0: performance.now(), sig: rows() }; lt.keys.push(lt.pending.t0);
  }, true);
  const settle = () => {
    const p = lt.pending; if (!p) return;
    if (rows() !== p.sig && rows() !== '') { lt.done.push({ key: p.key, ms: performance.now() - p.t0 }); lt.pending = null; }
  };
  const start = () => {
    new MutationObserver(settle).observe(document.documentElement, { subtree: true, childList: true, characterData: true });
    let last = '';
    setInterval(() => {
      settle();
      const r = rows();
      if (r) lt.had = true; else if (lt.had) lt.blank++;
      const q = (document.getElementById('qpos') || {}).textContent || '';
      const bad = document.querySelector('#p-tscript .msg.err');
      if (bad) lt.errs.push(bad.textContent.slice(0, 80));
      if (/unreachable|no script|no more/i.test(q)) lt.errs.push('qpos: ' + q);
      if (/failed to fetch/i.test((document.getElementById('p-tscript') || {}).textContent || '')) lt.errs.push('failed to fetch shown');
      if (/unreachable/i.test((document.getElementById('p-tscript') || {}).textContent || '')) lt.stale++;
      const d = document.getElementById('dot'), c = d ? (d.classList.contains('on') ? 'on' : d.classList.contains('amber') ? 'amber' : 'red') : 'none';
      if (c !== last) { last = c; lt.dot.push({ t: performance.now(), c }); }
    }, 40);
  };
  // not at DOMContentLoaded: the app's module scripts can hold that for tens of seconds on a bad link, long after the script text is on screen,
  // and a press in that window would go unobserved until it fired (a harness artifact that looked like a 4 s press)
  const iv = setInterval(() => { if (document.documentElement) { clearInterval(iv); start(); lt.started = true; } }, 2);
})();
"""


def find_chrome() -> str | None:
    if os.environ.get("LOSSTEST_CHROME"):
        return os.environ["LOSSTEST_CHROME"]
    for pat in ("~/.cache/ms-playwright/chromium-*/chrome-linux64/chrome", "~/.cache/ms-playwright/chromium-*/chrome-linux/chrome"):
        hits = sorted(glob.glob(os.path.expanduser(pat)))
        if hits:
            return hits[-1]
    return shutil.which("chromium") or shutil.which("google-chrome") or None


def pct(xs: list[float], q: float) -> float:
    s = sorted(xs)
    return s[min(len(s) - 1, int(q * len(s)))] if s else float("nan")


async def press(page, key: str, timeout_s: float) -> float | None:
    """One key press -> ms until the script text changed (None = it did not within timeout_s)."""
    n = await page.evaluate("window.__lt.done.length")
    await page.keyboard.press(key)
    end = time.monotonic() + timeout_s
    while time.monotonic() < end:
        d = await page.evaluate(f"window.__lt.done.slice({n})")
        if d:
            return d[0]["ms"]
        await asyncio.sleep(0.02)
    await page.evaluate("window.__lt.pending = null")
    return None


def row_stats(label: str, ms: list[float | None], budget: float) -> dict:
    got = [m for m in ms if m is not None]
    return {"phase": label, "presses": len(ms), "changed": len(got), "never": len(ms) - len(got),
            "p50": pct(got, .5), "p95": pct(got, .95), "max": max(got) if got else float("nan"),
            "over": sum(1 for m in ms if m is None or m >= budget)}


async def run(a) -> int:
    from playwright.async_api import async_playwright
    spawned = None
    target = a.target
    try:
        if a.spawn_server:
            port = free_port()
            spawned = spawn_server(Path(a.spawn_server).resolve(), port)
            target = f"http://127.0.0.1:{port}"
        if not target:
            print("need --target <url> or --spawn-server <eagle-live checkout>", file=sys.stderr)
            return 2
        host, port = target.replace("http://", "").rstrip("/").split(":")[:2]
        if a.seed_secret_file:
            seed(target.rstrip("/"), Path(a.seed_secret_file).read_text().strip())
        q = http("GET", target.rstrip("/") + "/queue")
        if q.get("count", 0) < 26:
            print(f"the target's queue has {q.get('count', 0)} scripts, the run needs 26+ (ArrowRight x20 then ArrowLeft x5 must all move).\n"
                  "Seed it: --seed-secret-file <file with the X-Eagle-Live-Write secret>, or use --spawn-server.", file=sys.stderr)
            return 2
        proxy = await Proxy(host, int(port), seed=a.seed).start()
        proxy.set_profile(a.profile if PROFILES[a.profile].outage_s == 0 else "clean")
        chrome = find_chrome()
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True, **({"executable_path": chrome} if chrome else {}))
            try:
                ctx = await browser.new_context(viewport={"width": 1280, "height": 800})
                page = await ctx.new_page()
                await page.add_init_script(PAGE_JS)
                t0 = time.monotonic()
                for attempt in range(3):   # the profile resets 2% of connections, the first navigation included: that is the link, not a failure to report
                    try:
                        await page.goto(f"http://127.0.0.1:{proxy.port}/ui/app.html", wait_until="commit", timeout=a.load_timeout * 1000)
                        break
                    except Exception as e:  # noqa: BLE001
                        if attempt == 2 or "ERR_CONNECTION_RESET" not in str(e):
                            raise
                try:
                    await page.wait_for_function("window.__ltRows && window.__ltRows().length > 0", timeout=a.load_timeout * 1000)
                except Exception:
                    print(f"FAIL: the script never showed within {a.load_timeout} s through the {a.profile} proxy", file=sys.stderr)
                    return 1
                load_s = time.monotonic() - t0
                await page.wait_for_function("window.__lt && window.__lt.started", timeout=a.load_timeout * 1000)
                await page.evaluate("document.body.focus()")
                await asyncio.sleep(2)   # let the first polls settle so they are not counted as a press

                seq = ["ArrowRight"] * 20 + ["ArrowLeft"] * 5
                A: list[float | None] = []
                for k in seq:
                    A.append(await press(page, k, a.press_timeout))
                    if A[-1] is None or A[-1] >= a.budget_ms:   # what the page was doing: the long tasks (>50 ms) around the slow press, and the app's own performance marks
                        t = await page.evaluate("window.__lt.keys[window.__lt.keys.length - 1]")
                        lg = await page.evaluate(f"window.__lt.long.filter(x => x[0] + x[1] >= {t} && x[0] <= {t} + {(A[-1] or 5000)}).map(x => [Math.round(x[0] - {t}), Math.round(x[1])])")
                        mk = await page.evaluate(f"performance.getEntriesByType('mark').filter(x => x.startTime >= {t} - 100 && x.startTime <= {t} + 1000).map(x => [Math.round(x.startTime - {t}), x.name])")
                        print(f"slow press #{len(A)} {k}: {A[-1] and round(A[-1])} ms; long tasks (offset, ms) {lg}; app marks {mk}", file=sys.stderr)
                    await asyncio.sleep(a.gap)
                res = {"load_s": round(load_s, 1), "profile": a.profile, "rows": [row_stats(f"{a.profile} 20xR 5xL", A, a.budget_ms)]}

                B: list[float | None] = []
                recover = None
                if not a.no_outage:
                    out = PROFILES["outage-30s"]
                    proxy.set_profile("outage-30s")
                    t_out = time.monotonic()
                    await asyncio.sleep(1)
                    for _ in range(10):
                        B.append(await press(page, "ArrowRight", 2.0))
                        await asyncio.sleep(0.3)
                    left = out.outage_s - (time.monotonic() - t_out)
                    if left > 0:
                        await asyncio.sleep(left + 0.2)      # the outage ends; the link is back at cairo-wifi quality
                    t_back = time.monotonic()
                    try:
                        await page.wait_for_function("document.getElementById('dot').classList.contains('on')", timeout=a.recover_s * 1000, polling=100)
                        recover = time.monotonic() - t_back
                    except Exception:
                        recover = None
                    res["rows"].append(row_stats("outage-30s 10xR", B, a.budget_ms))
                lt = await page.evaluate("({blank: window.__lt.blank, errs: [...new Set(window.__lt.errs)], stale: window.__lt.stale, dots: window.__lt.dot.map(d => d.c)})")
                res.update(lt=lt, recover_s=None if recover is None else round(recover, 1), proxy=proxy.stats)
            finally:
                await browser.close()
                await proxy.stop()
        return report(res, a, bool(B))
    finally:
        if spawned:
            stop_server(*spawned)


def report(res: dict, a, outage: bool) -> int:
    r0 = res["rows"][0]
    lt = res["lt"]
    ok = lambda b: "PASS" if b else "FAIL"
    f = lambda x: "n/a" if x != x else f"{x:.0f}"
    print(f"\nlosstest  target={a.target or 'spawned'}  profile={a.profile}  budget={a.budget_ms:.0f} ms  page loaded in {res['load_s']} s")
    print(f"{'phase':<22}{'presses':>8}{'moved':>7}{'p50 ms':>9}{'p95 ms':>9}{'max ms':>9}{'>= budget':>11}")
    for r in res["rows"]:
        print(f"{r['phase']:<22}{r['presses']:>8}{r['changed']:>7}{f(r['p50']):>9}{f(r['p95']):>9}{f(r['max']):>9}{r['over']:>11}")
    checks = [("every press under budget (cairo-wifi)", r0["over"] == 0, f"{r0['over']} of {r0['presses']} over")]
    if outage:
        r1 = res["rows"][1]
        checks.append(("text still changes in outage, locally", r1["over"] == 0, f"{r1['changed']}/{r1['presses']} moved, {r1['over']} over budget"))
    checks.append(("never blank, no error state", lt["blank"] == 0 and not lt["errs"], f"blank samples {lt['blank']}; errors {lt['errs'] or 'none'}"))
    if outage:
        checks.append((f"sync badge green within {a.recover_s:.0f} s of recovery", res["recover_s"] is not None,
                       "never recovered" if res["recover_s"] is None else f"{res['recover_s']} s; badge went {' > '.join(lt['dots'])}"))
    print()
    for name, passed, detail in checks:
        print(f"  {ok(passed):<5} {name:<44} {detail}")
    allok = all(c[1] for c in checks)
    print(f"\nRESULT: {ok(allok)}   (proxy: {res['proxy']['chunks']} chunks, {res['proxy']['late']} delayed by loss, {res['proxy']['resets']} resets; "
          f"'server unreachable' notice shown {lt['stale']} samples)")
    if a.json:
        Path(a.json).write_text(json.dumps({**res, "pass": allok, "checks": [(n, p, d) for n, p, d in checks]}, indent=1))
    return 0 if allok else 1


def serve(a) -> int:
    p, tmp = spawn_server(Path(a.eagle_live_dir).resolve(), a.port)
    print(f"test Eagle Live on http://127.0.0.1:{a.port} seeded with {N_SCRIPTS} scripts; write secret {SECRET}; Ctrl-C stops and removes it", flush=True)
    try:
        signal.sigwait({signal.SIGINT, signal.SIGTERM})
    finally:
        stop_server(p, tmp)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(prog="losstest", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run the loss test and print a pass/fail table")
    r.add_argument("--target", help="a Eagle Live server, e.g. http://127.0.0.1:8786 (its queue needs 26+ scripts)")
    r.add_argument("--spawn-server", metavar="EAGLE_LIVE_DIR", help="start a throwaway seeded server from this checkout, remove it after")
    r.add_argument("--seed-secret-file", help="seed the target's queue (POST /queue) with this X-Eagle-Live-Write secret; WRITES to the target")
    r.add_argument("--profile", default="cairo-wifi", choices=[p for p in PROFILES if p != "clean"])
    r.add_argument("--budget-ms", type=float, default=50)
    r.add_argument("--recover-s", type=float, default=20)
    r.add_argument("--press-timeout", type=float, default=12, help="seconds to wait for one press to change the text")
    r.add_argument("--gap", type=float, default=0.4, help="seconds between presses")
    r.add_argument("--load-timeout", type=float, default=120)
    r.add_argument("--no-outage", action="store_true")
    r.add_argument("--seed", type=int, default=7, help="random seed of the proxy, so a run repeats")
    r.add_argument("--json", help="also write the result here")
    s = sub.add_parser("serve", help="a seeded test Eagle Live on its own port")
    s.add_argument("--eagle-live-dir", default=str(Path(__file__).resolve().parents[2]))
    s.add_argument("--port", type=int, default=18786)
    a = ap.parse_args()
    return asyncio.run(run(a)) if a.cmd == "run" else serve(a)


if __name__ == "__main__":
    sys.exit(main())
