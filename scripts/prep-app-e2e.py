#!/usr/bin/env python3
"""prep-app-e2e.py: the Prep tab of the one Expo app (/app/) in headless Chromium against a real server and the shipped packs.
Home: the next interview from a fixed calendar file, venue cards, no chip row / "Pick a venue." / external practice link. Company card: format,
rules, sourced tests, theme x story grid, sources; model answers hidden until "Read answers". Screenshots at 1084x590 and 390x844 go to SHOTS.

  SHOTS=/dir python3 scripts/prep-app-e2e.py    needs: playwright (+ chromium, CHROMIUM=<path>), aiohttp"""
import datetime as dt, json, math, os, socket, struct, subprocess, sys, tempfile, time, wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
from playwright.sync_api import sync_playwright

def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

tmp = Path(tempfile.mkdtemp(prefix="vizier-prep-"))
now = dt.datetime.now(dt.timezone.utc)
ev = tmp / "ev.json"
ev.write_text(json.dumps([{"summary": "AI interview: Mercor", "start": (now + dt.timedelta(hours=3)).isoformat(), "end": (now + dt.timedelta(hours=4)).isoformat()}]))
wav = tmp / "mic.wav"   # a 1 s tone every 4 s for 100 s, played once (%noloop): each recording hears him speak, then stop for 3 s
with wave.open(str(wav), "w") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
    w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(i / 16000 * 2 * math.pi * 300)) if i % 64000 < 16000 else 0) for i in range(16000 * 100)))
shots = Path(os.environ.get("SHOTS") or tmp); shots.mkdir(parents=True, exist_ok=True)
port = free_port()
env = {**os.environ, "VIZIER_DATA": str(tmp / "data"), "VIZIER_CAL_EVENTS_FILE": str(ev), "VIZIER_PRACTICE_PRELOAD": "0"}
srv = subprocess.Popen([sys.executable, str(ROOT / "server" / "vizier.py"), "--port", str(port)], env=env, cwd=ROOT / "server", stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
S = f"http://127.0.0.1:{port}"
for _ in range(60):
    try: socket.create_connection(("127.0.0.1", port), 0.2).close(); break
    except OSError: time.sleep(0.2)
fails = []
def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what, flush=True)
    if not ok: fails.append(what)
try:
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("CHROMIUM") or None, args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", f"--use-file-for-fake-audio-capture={wav}%noloop"])
        for name, (w, h) in {"1084x590": (1084, 590), "390x844": (390, 844)}.items():
            pg = b.new_page(viewport={"width": w, "height": h})
            posts = []
            pg.on("request", lambda r: posts.append(r.url) if r.method == "POST" and "/api/vizier/voice" in r.url else None)
            pg.goto(S + "/app/"); pg.wait_for_selector("text=Calls", timeout=30000)
            pg.get_by_role("tab", name="Prep").click(); pg.wait_for_selector("text=Next interview", timeout=15000)
            pg.wait_for_selector("text=AI interview: Mercor", timeout=15000)
            body = pg.inner_text("body")
            check("in 2 h" in body or "in 3 h" in body, f"{name}: countdown to the calendar event shown")
            check("Pick a venue" not in body and "Practice this interview" not in body, f"{name}: no chip-row empty state or external practice link")
            check("Talk to Eagle" not in body and "Eagle voice" not in body, f"{name}: no voice switch or chip in Prep")
            pg.screenshot(path=str(shots / f"prep-home-{name}.png"))
            pg.get_by_role("button", name="Open prep").click(); pg.wait_for_selector("text=Question themes and your stories", timeout=15000)
            body = pg.inner_text("body")
            low = body.lower()
            check("what they test" in low and "don't say or do" in low and "sources" in low, f"{name}: company card sections")
            check("I'm a software engineer" not in body and "Read answers" in body, f"{name}: model answers hidden behind Read answers")
            pg.screenshot(path=str(shots / f"prep-card-{name}.png"))

            # the mock room (the answer route is stubbed here; the server loop is covered by pytest): follow-up, next question, done
            pg.get_by_role("button", name="Start mock").click(); pg.wait_for_selector("text=Setup", timeout=5000)
            pg.get_by_role("button", name="5 minutes").click()
            pg.screenshot(path=str(shots / f"prep-mock-setup-{name}.png"))
            replies = iter([{"ok": True, "next": "followup", "followup_text": "What was the measurable result?"},
                            {"ok": True, "next": "question", "question": {"id": "q2", "q": "Tell me about a hard bug you debugged."}},
                            {"ok": True, "next": "done"}])
            answers = []
            def stub(route):
                answers.append(route.request.headers.get("content-type"))
                route.fulfill(status=200, content_type="application/json", body=json.dumps(next(replies)))
            pg.route("**/practice/*/answer*", stub)
            pg.get_by_role("button", name="Begin").click(); pg.wait_for_selector("text=Walk me through your background", timeout=15000)
            check("Question 1 of 3" in pg.inner_text("body"), f"{name}: mock room shows the question and its count")
            pg.wait_for_selector("text=What was the measurable result?", timeout=90000)
            check("follow-up" in pg.inner_text("body").lower(), f"{name}: the server's follow-up is asked")
            pg.screenshot(path=str(shots / f"prep-mock-room-{name}.png"))
            pg.wait_for_selector("text=Tell me about a hard bug", timeout=90000)
            pg.wait_for_selector("text=Mock finished", timeout=120000)
            check(len(answers) == 3 and all("audio/pcm" in (a or "") for a in answers), f"{name}: three recorded answers posted as PCM")
            pg.unroute("**/practice/*/answer*")
            REPORT = {"ok": True, "ready": True, "id": "x", "venue": "mercor", "questions": [], "turns": [
                {"qid": "q1", "kind": "question", "asked": "Walk me through your background.", "answer": "At Kratos the scrape took 55 seconds. I moved it to background polling and now it takes 40 ms.", "seconds": 44},
                {"qid": "q1", "kind": "followup", "asked": "What was the measurable result?", "answer": "Um, it was a lot faster.", "seconds": 6}],
                "report": {"scored": True, "verdict": "Lean Hire", "why": "Concrete story, thin on the result under follow-up.",
                  "criteria": {k: {"label": l, "score": sc, "quote": q, "note": n} for k, l, sc, q, n in [
                    ("structure", "Structure", 3, "I moved it to background polling", "Situation, action and result in order."),
                    ("specificity", "Specificity", 2, "it was a lot faster", "Gave the number once, dropped it on the probe."),
                    ("ownership", "Ownership", 4, "I moved it to background polling", "Clearly his own work."),
                    ("relevance", "Relevance", 3, "", "On the question."),
                    ("story_fit", "Story fit", 3, "At Kratos the scrape took 55 seconds", "Right story.")]},
                  "gaps": [{"theme": "Background and proudest project", "note": "Repeat the number under a follow-up."}],
                  "moments": [{"qid": "q1", "quote": "it was a lot faster", "fix": "It dropped from almost a minute to well under a tenth of a second."}],
                  "delivery": {"answers": 2, "avg_seconds": 25, "wpm": 150, "fillers": {"count": 1, "by_word": {"um": 1}}, "in_band": 1, "too_short": 1, "too_long": 0}}}
            pg.route("**/practice/*/report*", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(REPORT)))
            starts = []
            pg.on("request", lambda r: starts.append(r.post_data) if r.method == "POST" and r.url.endswith("/practice/start") else None)
            pg.get_by_role("button", name="Close").click(); pg.wait_for_selector("text=Lean Hire", timeout=15000)
            body = pg.inner_text("body")
            check("Specificity" in body and "it was a lot faster" in body and "Drill this" in body and "Replay" in body.title().replace("REPLAY", "Replay"), f"{name}: debrief shows verdict, rubric with quotes, gaps with Drill this, replay")
            pg.screenshot(path=str(shots / f"prep-debrief-{name}.png"))
            pg.get_by_role("button", name="Drill this: Background and proudest project").click(); pg.wait_for_selector("text=Setup", timeout=5000)
            pg.route("**/practice/*/answer*", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "next": "done"})))
            pg.get_by_role("button", name="Begin").click(); pg.wait_for_selector("text=Mock finished", timeout=90000)
            check(any(x and '"themes": ["Background and proudest project"]' in x.replace('":["', '": ["') for x in starts), f"{name}: Drill this starts a mock on that theme")
            pg.unroute("**/practice/*/answer*"); pg.unroute("**/practice/*/report*")
            pg.get_by_role("button", name="Close").click(); pg.wait_for_selector("text=Debrief", timeout=5000)
            pg.get_by_role("button", name="Back").click(); pg.wait_for_selector("text=Mercor AI interview prep", timeout=5000)
            pg.get_by_role("button", name="Read answers").click(); pg.wait_for_selector("text=1. Walk me through", timeout=5000)
            check(True, f"{name}: Read answers lists the questions")
            check("Minute to instant" in pg.inner_text("body"), f"{name}: a story card shows its hook")
            pg.get_by_role("button", name="exact").first.click()
            check("55 s to 40 ms" in pg.inner_text("body"), f"{name}: exact figures sit behind the exact toggle")
            pg.screenshot(path=str(shots / f"prep-card-answers-{name}.png"))
            pg.get_by_role("button", name="Drill").click(); pg.wait_for_selector("text=Say it out loud", timeout=5000)
            pg.get_by_role("button", name="Reveal card").click(); pg.wait_for_selector("text=HIT", timeout=5000)
            pg.screenshot(path=str(shots / f"prep-drill-{name}.png"))
            pg.get_by_role("button", name="MISS").click()
            pg.get_by_role("button", name="Back").click(); pg.get_by_role("button", name="Drill").click(); pg.wait_for_selector("text=Say it out loud", timeout=5000)
            check("Walk me through your background" in pg.inner_text("body"), f"{name}: the missed question comes back first")
            pg.get_by_role("button", name="Back").click(); pg.get_by_role("button", name="Back").click(); pg.wait_for_selector("text=Next interview", timeout=5000)
            check(not posts, f"{name}: nothing POSTs a voice switch from Prep")
            pg.close()
        b.close()
finally:
    srv.terminate()
print("FAILED" if fails else "PASS")
sys.exit(1 if fails else 0)
