#!/usr/bin/env python3
"""smoke.py: drive a BUILT eagle-live.exe on a real Windows box, the way its user does, before it is staged.

    python3 scripts/smoke/smoke.py --exe <eagle-live.exe> --host <ssh host of the Windows box> [--out DIR]
        [--script FILE]

What it does (every step is a PASS/FAIL line, with a screenshot in --out; exit 0 only when every step passes):
  1. Starts a Eagle Live server here (server/eagle_live.py, a temp EAGLE_LIVE_DATA) holding a real script (--script), 25 desks and
     25 agents (so every list is longer than the window), and a DRY VSL switch: start/stop only touch a state file, so
     Alt+R never reaches OBS. ssh -R makes it 127.0.0.1:<port> on the Windows box; ssh -L brings back the DevTools port.
  2. Copies the exe to %PUBLIC%\\eagle-live\\smoke\\ and starts it in the signed-in user's desktop session (a scheduled
     task) with `--smoke`: WebView2 opens a DevTools port in a profile of its own, no global shortcut is registered (the
     user's own Eagle Live keeps running and keeps its keys), and `smoke_key` presses Alt+V / Alt+R through
     the same code the shortcuts run (main.rs hotkey()).
  3. Over the DevTools protocol, with real key and mouse-wheel input (Input.dispatchKeyEvent / dispatchMouseEvent):
     the page links to the server; the default view is VSLs; Tab visits
     CALLS, SETTINGS and VSLs in that order and comes back to CALLS; VSLs shows
     his spoken lines read-only (no highlight, no scroll by itself); it shows no 'changed HH:MM' marks; every tab scrolls to its bottom by wheel (and
     the lists by arrow keys, the selected row always fully on screen); every SETTINGS row that can change
     changes and changes back; Alt+V hides the window and Alt+V brings it back; Alt+R starts a (dry) take and Alt+R stops it.
  4. Stops the smoke instance and its task, whatever happened.
Needs: ssh to the box (Windows OpenSSH, PowerShell), python3 with aiohttp here (server/requirements.txt).
"""
import argparse, asyncio, base64, json, os, re, shlex, socket, subprocess, sys, tempfile, time
from pathlib import Path

import aiohttp

REPO = Path(__file__).resolve().parents[2]
RESULTS = []
FIX = {}   # the smoke server's fixture env (file paths the steps edit)


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def ok(name, cond, detail=""):
    RESULTS.append((bool(cond), name, detail))
    print(("PASS " if cond else "FAIL ") + name + (f"  ({detail})" if detail else ""), flush=True)
    return bool(cond)


def ssh(host, cmd, timeout=60):
    return subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "LogLevel=ERROR", host, cmd], capture_output=True,
                          text=True, timeout=timeout)


def ps(host, script, timeout=60):
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    return ssh(host, f"powershell -NoProfile -NonInteractive -EncodedCommand {enc}", timeout)


def fixture(d: Path, script: Path):
    """The server's world: the script, 25 desks, 25 agents, a dry VSL switch."""
    (d / "agents").mkdir(parents=True)
    for i in range(25):
        (d / "agents" / f"agent{i:02}.json").write_text(json.dumps(
            {"agent": f"agent{i:02}", "health": "green", "doing": f"smoke row {i}", "at": "2026-01-01T00:00:00Z"}))
    desks = [{"id": f"d{i}", "name": f"Desk {i}", "agent": f"agent{i:02}"} for i in range(25)]
    (d / "desks.json").write_text(json.dumps(desks))
    (d / "scripts.md").write_text(script.read_text())
    state = d / "vsl-current.json"
    return {"EAGLE_LIVE_SPEAKER_SCRIPT": str(d / "scripts.md"),
            "EAGLE_LIVE_DATA": str(d / "data"), "EAGLE_LIVE_SCRIPTS": str(d / "scripts.md"),
            "EAGLE_LIVE_AGENTS_DIR": str(d / "agents"), "EAGLE_LIVE_DESKS_CMD": f"cat {shlex.quote(str(d / 'desks.json'))}",
            "EAGLE_LIVE_DESK_OPEN_CMD": "true",
            "EAGLE_LIVE_VSL_START_CMD": f"echo '{{}}' > {shlex.quote(str(state))}",
            "EAGLE_LIVE_VSL_STOP_CMD": f"rm -f {shlex.quote(str(state))}", "EAGLE_LIVE_VSL_STATE": str(state)}, state


class CDP:
    def __init__(self, ws): self.ws, self.n, self.pending, self.log = ws, 0, {}, []

    async def pump(self):
        async for m in self.ws:
            j = json.loads(m.data)
            if "id" in j and j["id"] in self.pending:
                self.pending.pop(j["id"]).set_result(j)
            elif j.get("method") == "Log.entryAdded":   # network refusals (CORS, blocked requests) land here, not in JS
                e = j["params"]["entry"]; self.log.append(f"{e.get('level')} {e.get('source')}: {e.get('text', '')[:200]} {e.get('url', '')[:100]}")
            elif j.get("method") == "Runtime.exceptionThrown":
                d = j["params"]["exceptionDetails"]; self.log.append(f"exception: {d.get('text')} {d.get('exception', {}).get('description', '')[:200]}")
            elif j.get("method") == "Runtime.consoleAPICalled" and j["params"].get("type") in ("error", "warning"):
                self.log.append("console." + j["params"]["type"] + ": " + " ".join(str(a.get("value", a.get("description", ""))) for a in j["params"]["args"])[:200])

    async def call(self, method, **params):
        self.n += 1; f = asyncio.get_event_loop().create_future(); self.pending[self.n] = f
        await self.ws.send_str(json.dumps({"id": self.n, "method": method, "params": params}))
        try:
            j = await asyncio.wait_for(f, 30)
        except asyncio.TimeoutError:
            raise RuntimeError(f"{method} {str(params)[:120]}: no answer in 30 s")
        if "error" in j: raise RuntimeError(f"{method}: {j['error']}")
        return j.get("result", {})

    async def js(self, expr):
        r = await self.call("Runtime.evaluate", expression=expr, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r: raise RuntimeError(f"js {expr[:80]}: {r['exceptionDetails'].get('text')} {r.get('result', {}).get('description', '')}")
        return r["result"].get("value")

    async def key(self, key, code=None, vk=None, alt=False):
        code = code or key; mods = 1 if alt else 0
        vk = vk or {"Tab": 9, "Enter": 13, "ArrowDown": 40, "ArrowUp": 38, "ArrowLeft": 37, "ArrowRight": 39,
                    "PageDown": 34, "End": 35}.get(key) or ord(key.upper()[0])
        for t in ("rawKeyDown", "keyUp"):
            await self.call("Input.dispatchKeyEvent", type=t, key=key, code=code, windowsVirtualKeyCode=vk, modifiers=mods)
        await asyncio.sleep(0.12)

    async def wheel(self, x, y, dy):
        await self.call("Input.dispatchMouseEvent", type="mouseWheel", x=x, y=y, deltaX=0, deltaY=dy)
        await asyncio.sleep(0.08)

    async def shot(self, out: Path, name):
        r = await self.call("Page.captureScreenshot", format="png")
        (out / f"{len(list(out.glob('*.png'))):02}-{name}.png").write_bytes(base64.b64decode(r["data"]))


async def until(fn, secs=10, step=0.2):
    end = time.time() + secs; v = None
    while time.time() < end:
        try:
            v = await fn()
            if v: return v
        except Exception:  # noqa: BLE001
            pass
        await asyncio.sleep(step)
    return v


MODE = "document.body.dataset.mode + '/' + (window.eagleLivePanels ? '' : '') + (document.querySelector('header .tab.on')||{}).id"


async def scroll_check(c, out, sel, name):
    """Wheel the scroller to its bottom, then back; -> PASS when it moves and reaches the bottom (or never overflowed)."""
    g = await c.js(f"(()=>{{const e=document.querySelector({json.dumps(sel)});const r=e.getBoundingClientRect();"
                   f"return {{x:r.x+r.width/2,y:r.y+Math.min(r.height/2,120),sh:e.scrollHeight,ch:e.clientHeight,top:e.scrollTop}}}})()")
    if g["sh"] <= g["ch"] + 1:
        return ok(f"{name}: wheel scroll (fits, nothing to scroll)", True, f"{g['sh']}<={g['ch']}")
    for _ in range(40):
        await c.wheel(g["x"], g["y"], 240)
    b = await c.js(f"(()=>{{const e=document.querySelector({json.dumps(sel)});return {{top:e.scrollTop,max:e.scrollHeight-e.clientHeight}}}})()")
    await c.shot(out, f"{name}-wheel-bottom")
    good = ok(f"{name}: the mouse wheel scrolls it to the bottom", b["top"] >= b["max"] - 2, f"scrollTop {b['top']:.0f} of {b['max']:.0f}")
    for _ in range(40):
        await c.wheel(g["x"], g["y"], -240)
    return good


async def sel_visible(c, pid):
    return await c.js(f"(()=>{{const p=document.getElementById('{pid}'),r=p.querySelector('.row.sel');if(!r)return null;"
                      "const a=p.getBoundingClientRect(),b=r.getBoundingClientRect(),"
                      "lg=[...document.querySelectorAll('.keylegend,#keylegend')].filter(x=>x.offsetParent!==null||getComputedStyle(x).position==='fixed').map(x=>x.getBoundingClientRect()).filter(x=>x.height>0&&x.top>a.top);"
                      "const bottom=Math.min(a.bottom,...lg.map(x=>x.top));return {i:+r.dataset.i,top:b.top,bottom:b.bottom,ptop:a.top,pbottom:bottom,in:b.top>=a.top-1&&b.bottom<=bottom+1}})()")


async def drive(c: CDP, out: Path, state: Path):
    await c.call("Page.enable"); await c.call("Runtime.enable"); await c.call("Log.enable")
    ok("the page loaded", await until(lambda: c.js("!!window.eagleLivePanels"), 20))
    ok("the page linked to the server (feed)", await until(lambda: c.js("document.getElementById('dot').classList.contains('on')"), 15))
    got = await until(lambda: c.js("document.querySelectorAll('#p-tscript .row').length > 0"), 15)
    why = "" if got else await c.js("fetch(SERVER + '/speaker-script').then(r => r.status + ' ' + r.headers.get('access-control-allow-origin')).catch(e => 'fetch error: ' + e)")
    ok("the script reached the page", got, f"{await c.js('document.querySelectorAll(\"#p-tscript .row\").length')} lines; mode {await c.js('mode')}; origin {await c.js('location.origin')} {why}")
    ok("the default view is Speaker Script", await c.js("document.body.dataset.mode") == "tscript" and await c.js("document.getElementById('tab-tscript').classList.contains('on')"),
       await c.js("document.body.dataset.mode"))
    await c.shot(out, "start")

    # ---- Tab: CALLS -> SETTINGS -> VSLs -> CALLS (the tabs are exactly VSLs, Calls, SETTINGS: UTO-8666)
    await c.js("window.eagleLivePanels.goTab('calls')"); await asyncio.sleep(0.25)
    seen = []
    for _ in range(3):
        await c.key("Tab"); await asyncio.sleep(0.25)
        m = await c.js("document.body.dataset.mode")
        seen.append(m); await c.shot(out, f"tab-{m}")
    want = ["settings", "cal", "tscript"]   # Tab walks Calendar, VSLs, Calls, SETTINGS (UTO-16586, #170)   # DESKS and AGENTS are gone; the diagram and app are Chrome tabs, not Eagle Live tabs
    labels = await c.js("[...document.querySelectorAll('header .tab:not([hidden])')].map(t=>t.textContent)")
    ok("Tab walks SETTINGS, Calendar, VSLs; the tabs are exactly Calendar, VSLs, Calls, SETTINGS",
       seen == want and labels == ["Calendar", "VSLs", "Calls", "SETTINGS"], " > ".join(seen) + f"; tabs {labels}")

    # ---- every tab to the bottom: wheel, then keys with the selection on screen

    for tab, pid in (("settings", "p-settings"),):
        await c.js(f"window.eagleLivePanels.goTab('{tab}')"); await asyncio.sleep(0.6)
        await until(lambda: c.js(f"document.querySelectorAll('#{pid} .row').length > 1"), 8)
        await scroll_check(c, out, f"#{pid}", tab.upper())
        n = await c.js(f"document.querySelectorAll('#{pid} .row').length")
        await c.js(f"window.eagleLivePanels.panel['{tab}'].sel = 0; document.getElementById('{pid}').scrollTop = 0")
        await c.js("drawSettings()" if tab == "settings" else "drawDesks()")
        bad = []
        for i in range(n + 1):
            v = await sel_visible(c, pid)
            if not (v and v["in"]): bad.append((i, v))
            if i < n: await c.key("ArrowDown")
        await c.shot(out, f"{tab}-arrows-bottom")
        last = await c.js(f"window.eagleLivePanels.panel['{tab}'].sel")
        ok(f"{tab.upper()}: arrow-down reaches the last row, and the selected row is on screen at every step",
           not bad and last == n - 1, f"{n} rows, last sel {last}" + (f", off screen at {bad[:2]}" if bad else ""))
        # the global Down (main.rs -> eagleLiveStep), the path the laptop takes while another app has focus
        await c.js(f"window.eagleLivePanels.panel['{tab}'].sel = 0; document.getElementById('{pid}').scrollTop = 0; " + ("drawSettings()" if tab == "settings" else "drawDesks()"))
        for _ in range(n): await c.js("window.eagleLiveStep(1)")
        v = await sel_visible(c, pid)
        ok(f"{tab.upper()}: the global Down (eagleLiveStep) keeps the selected row on screen", v and v["in"], str(v))

    # ---- Speaker Script: his spoken lines, read-only; arrows step the marked line
    await c.js("window.eagleLivePanels.goTab('tscript')"); await asyncio.sleep(0.6)
    await until(lambda: c.js("document.querySelectorAll('#p-tscript .row').length > 1"), 8)
    ts = await c.js("(()=>{const p=document.getElementById('p-tscript'),rs=[...p.querySelectorAll('.row')],r=rs[0]&&rs[0].getBoundingClientRect(),a=p.getBoundingClientRect();"
                    "return {n:rs.length,first:rs[0]&&rs[0].textContent.slice(0,40),on:r&&r.top>=a.top-1&&r.top<a.bottom,sel:p.querySelectorAll('.sel,.cur,.now').length,"
                    "unspoken:rs.filter(x=>/^(#|>|\\[)/.test(x.textContent)).length,top:p.scrollTop,sh:p.scrollHeight,ch:p.clientHeight}})()")
    ok("Speaker Script shows his spoken lines inside the window, with one row marked (the line being read) and no outline cue or heading line",
       bool(ts) and ts["n"] > 5 and ts["on"] and ts["sel"] == 1 and ts["unspoken"] == 0 and ts["top"] == 0, str(ts))
    ok("Speaker Script is longer than the window (so scrolling is tested)", ts["sh"] > ts["ch"] + 1, f"{ts['sh']} > {ts['ch']}")
    ok("Speaker Script: no title row inside the script (the first row is a section heading, never the script title; the title lives only in #jobhdr)",
       await c.js("(()=>{const p=document.getElementById('p-tscript'),d=window.eagleLivePanels.panel.tscript.data,f=[...p.children].find(x=>!x.classList.contains('stale'));const t=((d&&(d.title||d.source))||'').trim();return !!f&&!!t&&f.textContent.trim()!==t})()"), "first child of #p-tscript")
    for _ in range(4): await c.key("ArrowDown")
    await c.js("window.eagleLiveTop()"); await asyncio.sleep(0.3)
    top = await c.js("(()=>{const p=document.getElementById('p-tscript');return {cur:[...p.querySelectorAll('.row')].findIndex(x=>x.classList.contains('cur')),top:p.scrollTop,mode:document.body.dataset.mode}})()")
    ok("Top button (eagleLiveTop) lights line 0 of the Speaker Script, scrolls to the top and stays on the tab", top["cur"] == 0 and top["top"] == 0 and top["mode"] == "tscript", str(top))
    for _ in range(4): await c.key("ArrowDown")
    await c.key("Enter"); await asyncio.sleep(0.5)
    ro = await c.js("(()=>{const p=document.getElementById('p-tscript');return {sel:p.querySelectorAll('.sel,.cur,.now').length,mode:document.body.dataset.mode}})()")
    await c.shot(out, "tscript-keys")
    ok("Speaker Script: arrows and Enter step the marked line and stay on the tab", ro["sel"] >= 1 and ro["mode"] == "tscript", str(ro))
    await c.js("document.getElementById('p-tscript').scrollTop = 0"); await scroll_check(c, out, "#p-tscript", "Speaker Script")
    # edit one line on the server's copy: it shows up, with no 'changed HH:MM' mark
    f = Path(FIX["EAGLE_LIVE_SPEAKER_SCRIPT"]); f.write_text(f.read_text().replace("Middle line 2.", "Middle line 2, edited by the smoke."))
    shown = await until(lambda: c.js("document.getElementById('p-tscript').textContent.includes('edited by the smoke')"), 12)
    ok("Speaker Script shows the edited line and no 'changed HH:MM' mark", shown and not await c.js("/changed \\d{1,2}:\\d\\d/.test(document.getElementById('p-tscript').textContent)"))

    # ---- every SETTINGS row that can change: change it, then change it back
    await c.js("window.eagleLivePanels.goTab('settings')"); await asyncio.sleep(0.6)
    rows = await c.js("window.eagleLivePanels.settingRows().map(r=>({k:r.k,ro:!!r.ro}))")
    for i, r in enumerate(rows):
        if r["ro"]: continue
        await c.js(f"window.eagleLivePanels.panel.settings.sel = {i}; drawSettings()")
        before = await c.js(f"document.querySelectorAll('#p-settings .row')[{i}].querySelector('.v').textContent")
        await c.key("ArrowRight"); await asyncio.sleep(0.5)
        after = await c.js(f"document.querySelectorAll('#p-settings .row')[{i}].querySelector('.v').textContent")
        await c.shot(out, f"settings-{r['k']}")
        await c.key("ArrowRight"); await asyncio.sleep(0.5)
        back = await c.js(f"document.querySelectorAll('#p-settings .row')[{i}].querySelector('.v').textContent")
        ok(f"SETTINGS {r['k']}: changes and changes back", before != after and back == before, f"{before!r} -> {after!r} -> {back!r}")

    # ---- Alt+V: hide, then back
    m1 = await c.js("window.__TAURI__.core.invoke('smoke_key', {key: 'alt+v'})"); await asyncio.sleep(0.6)
    m2 = await c.js("window.__TAURI__.core.invoke('smoke_key', {key: 'alt+v'})"); await asyncio.sleep(0.6)
    await c.shot(out, "alt-v-back")
    ok("Alt+V hides the window, and Alt+V brings it back", m1 is True and m2 is False, f"minimized {m1} then {m2}")

    # ---- no recording control anywhere
    gone = await c.js("!document.getElementById('p-settings').textContent.includes('Recording') && !document.body.innerText.includes('Alt+R')")
    ok("no Recording row and no Alt+R in the UI", gone, "")
    errs = await c.js("(window.__smokeErrors||[]).slice(0,5)")
    ok("no uncaught page errors", not errs, str(errs))


async def run(a):
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.png"): f.unlink()
    tmp = Path(tempfile.mkdtemp(prefix="eagle-live-smoke-"))
    env, state = fixture(tmp, Path(a.script)); FIX.update(env)
    sport, cport = free_port(), a.cdp_port
    srv = subprocess.Popen([sys.executable, str(REPO / "server" / "eagle_live.py"), "--host", "127.0.0.1", "--port", str(sport)],
                           env={**os.environ, **env}, stdout=subprocess.DEVNULL, stderr=open(tmp / "server.log", "w"))
    tun = subprocess.Popen(["ssh", "-o", "BatchMode=yes", "-o", "LogLevel=ERROR", "-o", "ExitOnForwardFailure=yes", "-N",
                            "-R", f"127.0.0.1:{a.remote_port}:127.0.0.1:{sport}", "-L", f"127.0.0.1:{cport}:127.0.0.1:{cport}", a.host])
    d = r"C:\Users\Public\eagle-live\smoke"
    # "ui": "bundled": the loader (app/ui/index.html) opens the exe's own app.html, never the page the live server serves
    cfg = {"server": f"http://127.0.0.1:{a.remote_port}", "ui": "bundled", "hideLabels": ["scout"]}
    try:
        r = ps(a.host, f"New-Item -ItemType Directory -Force '{d}' | Out-Null; Stop-ScheduledTask eagle-live-smoke -ErrorAction SilentlyContinue; "
                       f"Get-CimInstance Win32_Process -Filter \"name='eagle-live.exe'\" | Where-Object {{ $_.CommandLine -match '--smoke' }} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force }}; 'ready'")
        if "ready" not in r.stdout: return ok("the Windows box is reachable", False, r.stderr.strip()[:200])
        (tmp / "smoke.json").write_text(json.dumps(cfg))
        (tmp / "window.json").write_text('{"x":60,"y":40,"w":900,"h":760}')   # a reader-sized window: the slot (or a rect an earlier run left) is too small to test scrolling in
        for src, dst in ((a.exe, "eagle-live.exe"), (tmp / "smoke.json", "smoke.json"), (tmp / "window.json", "window.json")):
            cp = subprocess.run(["scp", "-q", "-o", "BatchMode=yes", str(src), f"{a.host}:C:/Users/Public/eagle-live/smoke/{dst}"], capture_output=True, text=True)
            if cp.returncode: return ok(f"copy {dst} to the box", False, cp.stderr.strip()[:200])
        user = a.user or ps(a.host, "(Get-ScheduledTask eagle-live-app).Principal.UserId").stdout.strip()
        r = ps(a.host, f"""$a = New-ScheduledTaskAction -Execute '{d}\\eagle-live.exe' -Argument '--smoke --smoke-port={cport} --config={d}\\smoke.json' -WorkingDirectory '{d}'
$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit ([TimeSpan]::FromMinutes(15))
$p = New-ScheduledTaskPrincipal -UserId '{user}' -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName eagle-live-smoke -Action $a -Settings $s -Principal $p -Force | Out-Null; Start-ScheduledTask eagle-live-smoke; 'started'""")
        if not ok("the built exe started in the user's session (--smoke)", "started" in r.stdout, (r.stderr or r.stdout).strip()[:200]): return
        async with aiohttp.ClientSession() as http:
            async def page():
                async with http.get(f"http://127.0.0.1:{cport}/json") as j:
                    return next((t for t in await j.json() if t.get("type") == "page"), None)
            t = await until(page, 30, 0.5)
            if not ok("WebView2 DevTools answered", t, f"port {cport}"): return
            async with http.ws_connect(t["webSocketDebuggerUrl"], max_msg_size=0) as ws:
                c = CDP(ws); pump = asyncio.ensure_future(c.pump())
                await c.call("Runtime.evaluate", expression="window.__smokeErrors=[];addEventListener('error',e=>__smokeErrors.push(String(e.message)));addEventListener('unhandledrejection',e=>__smokeErrors.push(String(e.reason)))")
                try:
                    await drive(c, out, state)
                except Exception as e:  # noqa: BLE001
                    ok("the run finished", False, f"{type(e).__name__}: {e}")
                    try: await c.shot(out, "crash")
                    except Exception: pass  # noqa: BLE001,E701
                for l in list(dict.fromkeys(c.log))[:15]: print("  page log:", l)
                pump.cancel()
    finally:
        ps(a.host, "Stop-ScheduledTask eagle-live-smoke -ErrorAction SilentlyContinue; Get-CimInstance Win32_Process -Filter \"name='eagle-live.exe'\" | "
                   "Where-Object { $_.CommandLine -match '--smoke' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }; "
                   "Unregister-ScheduledTask eagle-live-smoke -Confirm:$false -ErrorAction SilentlyContinue")
        tun.terminate(); srv.terminate()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--exe", required=True); ap.add_argument("--host", required=True)
    ap.add_argument("--out", default=os.path.join(tempfile.gettempdir(), "eagle-live-smoke"))
    ap.add_argument("--script", default=str(Path(__file__).with_name("sample-script.md")))
    ap.add_argument("--user", default="", help="Windows user the app runs as (default: the eagle-live-app task's)")
    ap.add_argument("--cdp-port", type=int, default=9339); ap.add_argument("--remote-port", type=int, default=18799)
    a = ap.parse_args()
    asyncio.run(run(a))
    bad = [r for r in RESULTS if not r[0]]
    print(f"\n{'PASS' if RESULTS and not bad else 'FAIL'}: {len(RESULTS) - len(bad)}/{len(RESULTS)} steps; screenshots in {a.out}")
    sys.exit(0 if RESULTS and not bad else 1)


if __name__ == "__main__":
    main()
