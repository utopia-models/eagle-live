// The laptop's Prompter: the same take path as the desktop page (app/ui/app2core.js), on the one app. The script is the SERVER's speaker script (GET /speaker-script),
// the line is moved only by his keys (Up / Down), every move is POSTed to /prompter/position (the cursor Eagle and the take's row_times follow; an unchanged one is
// re-sent every 5 s), Right / Left step the queue (POST /queue/go). No take buttons: he starts and stops OBS himself; the position posts are what the take's row_times follow.
// Arrow keys: the desktop app registers Up/Down/Left/Right/Tab as GLOBAL hotkeys (app/src/main.rs), so the page never sees them as key events; the app calls
// window.eagleLiveStep(+-1) / window.eagleLivePart(+-1) instead (the same hooks the classic page defines). Both paths are bound here.
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Pressable, ScrollView, View } from "react-native";
import { Text } from "../components/ui/text";
import { cn } from "../lib/utils";
import { ApiError, call, TAILNET } from "../api";
import { applyQueue, load as loadCache, position, pullPath, save as saveCache, target, type Cached, type Store } from "../scriptCache";
import { clampLine, keyAction, positionBody, shouldSend } from "../prompterKeys";
import { HOTKEY, advance, cueLabel, cueMs, fontLabel, nextCount, speedLabel, stepFont, stepSpeed, transportKey, type Act } from "../transport";
import { follow } from "../follow";
import { itemLinks, forPageUrl, FOR_PAGE, LIVE_DEMO, SYSTEM_DESIGN, UNIVERSE, type ItemLinks } from "../itemLinks";
import { useListen } from "../voice";
import { Chip, TimelineDrawer } from "../components/VideoDrawer";
import { applyStatus, isDrawerKey, isOpen, loadDrawer, saveDrawer, setOpen, type StatusMap } from "../videoStatus";

type View_ = { id: string; title: string; sha: string; label: string; lines: string[]; pos: number; count: number };
const post = (path: string, body: unknown = {}, ms = 10000) => call(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) }, ms);
const flat = (d: any): View_ => ({
  id: d?.queue?.id || "", title: d?.title || d?.source || "speaker script", sha: d?.sha || "", label: d?.label?.label || d?.job || "",
  lines: (d?.sections ?? []).flatMap((s: any) => (s.lines ?? []).map((l: any) => String(l.text ?? l))), pos: d?.queue?.pos ?? 0, count: d?.queue?.count ?? 0,
});

const fromCache = (c: Cached, s: Store): View_ => ({ id: c.id, title: c.title, sha: c.sha, label: c.label, lines: c.lines, ...position(s, c.id) });
const cid = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 10);
const sleep = (ms: number) => new Promise(r => setTimeout(r, ms));

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

// "N words · ~m:ss" next to the title line (GET /queue/item-context: the queue item's own text); the catalog chain and its error are never shown.
function useWords(id: string): string {
  const [w, setW] = useState("");
  useEffect(() => { setW(""); if (!id) return; let off = false; call("/queue/item-context?id=" + encodeURIComponent(id), undefined, 8000).then((d: any) => { if (!off && d?.words) setW(`${d.words} words · ~${mmss(d.seconds)}${d.max_seconds && d.seconds > d.max_seconds ? " · OVER the " + mmss(d.max_seconds) + " max" : d.target_seconds ? " · aim " + mmss(d.target_seconds) : ""}`); }).catch(() => {}); return () => { off = true; }; }, [id]);
  return w;
}
// The diagram and the demo are links in the header (Tyler 12-13: "no diagram, just put a link to it"): the desktop app's open_url command opens the browser (its webview
// never leaves Eagle Live), a plain page uses window.open. The item's meta comes from GET /queue (items[].meta).
const openUrl = async (url: string) => {
  const t = typeof window !== "undefined" ? (window as any).__TAURI__?.core : undefined;
  if (t) { try { await t.invoke("open_url", { url }); return; } catch {} }
  if (typeof window !== "undefined") window.open(url, "_blank", "noopener");
};
function useItemLinks(id: string): ItemLinks {
  const [l, setL] = useState<ItemLinks>({ systemDesign: "", demo: "", universe: false, universeUrl: "" });
  useEffect(() => {
    setL(itemLinks(id, null, TAILNET)); if (!id) return; let off = false;
    call("/queue", undefined, 8000).then(d => { const it = (d?.items ?? []).find((x: any) => x?.id === id); if (!off) setL(itemLinks(id, it ? { ...it.meta, source: it.source } : null, TAILNET)); }).catch(() => {});
    return () => { off = true; };
  }, [id]);
  return l;
}
export default function LaptopPrompter() {
  // local-first (scriptCache.ts): every script is held here, so a toggle draws at once and tells Ra in the background
  const store = useRef<Store>(null as any); if (!store.current) store.current = loadCache();
  const [v, setV] = useState<View_ | null>(() => { const s = store.current, c = s.items[s.last]; return c ? fromCache(c, s) : null; }), [cur, setCur] = useState(0), [err, setErr] = useState(""), [font, setFont] = useState(44), fails = useRef(0);
  const [flash, setFlash] = useState(""), [vh, setVh] = useState(600);   // vh: the scroll viewport height (above the control bar); as bottom padding it lets the last cue reach the top
  // transport (UTO-13841): play steps the cue on a timer after a 3-2-1; speed, mirror and voice-follow are his; nothing starts a take
  const [playing, setPlaying] = useState(false), [count, setCount] = useState(0), [speed, setSpeed] = useState(1), [mirror, setMirror] = useState(false);
  const [voice, setVoice] = useState(false), [voiceNote, setVoiceNote] = useState("");
  // per-script video status (chips) and the timeline drawer: statuses are cached like the scripts, so a toggle draws its chip at once; the drawer is collapsed unless this script was opened
  const [vs, setVs] = useState<StatusMap>(() => { try { return JSON.parse(window.localStorage.getItem("eagle-live.vstatus.v1") || "{}"); } catch { return {}; } });
  const [drawer, setDrawer] = useState(loadDrawer);
  const drawerRef = useRef(drawer); drawerRef.current = drawer;
  const sha = useRef(store.current.items[store.current.last]?.sha ?? ""), override = useRef<{ id: string; until: number } | null>(null),
    goPending = useRef<{ id: string; cid: string } | null>(null), goRun = useRef(false), curRef = useRef(0), vRef = useRef<View_ | null>(null), scroller = useRef<any>(null), h = useRef(600);
  curRef.current = cur; vRef.current = v;
  const say = (m: string) => { setFlash(m); setTimeout(() => setFlash(""), 2500); };

  const load = useCallback(async () => {
    try {
      const d = await call("/speaker-script", undefined, 8000), n = flat(d);
      const o = override.current;
      if (o && n.id !== o.id && Date.now() < o.until) return;   // a toggle Ra has not heard yet: its answer is the older script
      if (o && n.id === o.id) override.current = null;
      if (n.id) { const s = store.current, c = s.items[n.id]; n.pos = c ? position(s, n.id).pos : n.pos; n.count = s.order.length || n.count; if (s.last !== n.id) { s.last = n.id; saveCache(s); } }
      if (n.sha !== sha.current) { sha.current = n.sha; setCur(0); }   // a new script starts on its first line; otherwise only his keys move the line
      setV(n); setErr(""); fails.current = 0;
    } catch (e: any) { if (++fails.current >= 2) setErr(String(e?.message ?? e)); } // show the banner only after two misses in a row
  }, []);
  // prefetch: one delta pull (only what moved since `rev`) on load and every 3 s with the script poll; a changed script is swapped in without a reload
  const pull = useCallback(async () => {
    try {
      const s = store.current, q = await call(pullPath(s), undefined, 15000), n = applyQueue(s, q);
      n.last = s.last; store.current = n; saveCache(n);
      const shown = vRef.current, c = shown && n.items[shown.id];
      if (c && !override.current && (c.sha !== shown.sha || n.order.length !== shown.count || position(n, c.id).pos !== shown.pos)) { setV(fromCache(c, n)); }   // the script on screen was edited or moved in the queue
    } catch { /* offline: what is cached still reads and toggles */ }
  }, []);
  useEffect(() => { pull(); load(); const t = setInterval(() => { load(); pull(); }, 3000); return () => clearInterval(t); }, [load, pull]);
  useEffect(() => {   // the chips: one small read every 6 s, never on a toggle's path; a failed read keeps the chips held
    let off = false;
    const read = () => call("/queue/status", undefined, 8000).then(d => { if (off) return; setVs(p => { const n = applyStatus(p, d); try { window.localStorage.setItem("eagle-live.vstatus.v1", JSON.stringify(n)); } catch {} return n; }); }).catch(() => {});
    read(); const t = setInterval(read, 6000); return () => { off = true; clearInterval(t); };
  }, []);
  const toggleDrawer = useCallback(() => { const id = vRef.current?.id; if (!id) return; setDrawer(d => { const n = setOpen(d, id, !isOpen(d, id)); saveDrawer(n); return n; }); }, []);

  // tell Ra which script is up, in the background and never blocking the draw: the newest toggle wins, the same cid is retried so a repeat is not applied twice
  const runGo = useCallback(async () => {
    if (goRun.current) return;
    goRun.current = true;
    let wait = 400;
    while (goPending.current) {
      const g = goPending.current;
      try {
        await post("/queue/go", { id: g.id, cid: g.cid, quiet: true }, 4000);
        if (goPending.current === g) goPending.current = null;
        if (override.current?.id === g.id) override.current = { id: g.id, until: Date.now() + 4000 };
        wait = 400;
      } catch (e: any) {
        if (e instanceof ApiError && e.status >= 400 && e.status < 500) { if (goPending.current === g) goPending.current = null; override.current = null; say(String(e.message)); load(); }
        else { await sleep(wait); wait = Math.min(wait * 2, 5000); }   // no link: keep the toggle and retry until Ra answers
      }
    }
    goRun.current = false;
  }, [load]);
  const show = useCallback((c: Cached) => {
    const s = store.current, n = fromCache(c, s);
    sha.current = n.sha; s.last = c.id; saveCache(s);
    setCur(0); setV(n); setErr("");
    override.current = { id: c.id, until: Infinity }; goPending.current = { id: c.id, cid: cid() }; runGo();
  }, [runGo]);

  // where he is: POST /prompter/position on every move, and an unchanged one every 5 s so a restarted server learns it
  const lastBody = useRef(""), lastAt = useRef(0);
  const report = useCallback((force = false) => {
    const s = vRef.current; if (!s) return;
    const body = positionBody(s.title, s.lines, curRef.current), j = JSON.stringify(body);
    if (!shouldSend(lastBody.current, j, lastAt.current, Date.now(), s.lines.length, force)) return;
    lastBody.current = j; lastAt.current = Date.now();
    post("/prompter/position", body, 6000).catch(() => {});
  }, []);
  useEffect(() => { report(); }, [cur, v?.sha, v?.lines.length, report]);
  useEffect(() => { const t = setInterval(() => report(), 5000); return () => clearInterval(t); }, [report]);

  const move = useCallback((d: number) => { const n = vRef.current?.lines.length ?? 0; if (n) setCur(c => clampLine(c, d, n)); }, []);
  const step = useCallback(async (s: 1 | -1) => {
    const st = store.current, from = vRef.current?.id ?? "";
    if (from && st.order.includes(from)) { const t = target(st, from, { step: s }); if (t) show(t); else say("no more scripts that way"); return; }
    try { await post("/queue/go", { step: s, lite: true }); await load(); await pull(); } catch (e: any) { say(String(e?.message ?? e)); }   // nothing cached yet (first run, offline): the server walks it
  }, [load, pull, show]);
  const pick = useCallback((id: string) => { const t = target(store.current, "", { id }); if (t) show(t); }, [show]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.tagName === "INPUT") return;
      const mods = { ctrl: e.ctrlKey, alt: e.altKey, meta: e.metaKey };
      if (isDrawerKey(e.key, mods)) { toggleDrawer(); e.preventDefault(); return; }
      const t = transportKey(e.key, mods);
      if (t) { if (!(e.target as HTMLElement)?.closest?.("button,[role=button]") || t !== "play") { actRef.current(t); e.preventDefault(); } return; }
      const a = keyAction(e.key, mods); if (!a) return;
      if (a.kind === "line") move(a.d); else step(a.d);
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey, true);   // one capture-phase listener (document + window would move twice)
    const w = window as any; w.eagleLiveStep = (d: number) => move(d); w.eagleLivePart = (d: number) => step(d > 0 ? 1 : -1); w.eagleLiveGoto = (id: string) => pick(id);
    return () => { window.removeEventListener("keydown", onKey, true); delete w.eagleLiveStep; delete w.eagleLivePart; delete w.eagleLiveGoto; };
  }, [move, step, pick, toggleDrawer]);
  const act = useCallback((a: Act) => {
    switch (a) {
      case "play": if (playing || count > 0) { setPlaying(false); setCount(0); } else if ((vRef.current?.lines.length ?? 0) > 0) setCount(3); break;
      case "prev": move(-1); break;
      case "next": move(1); break;
      case "speedUp": setSpeed(x => stepSpeed(x, 1)); break;
      case "speedDown": setSpeed(x => stepSpeed(x, -1)); break;
      case "textUp": setFont(f => stepFont(f, 1)); break;
      case "textDown": setFont(f => stepFont(f, -1)); break;
      case "mirror": setMirror(m => !m); break;
    }
  }, [playing, count, move]);
  const actRef = useRef(act); actRef.current = act;
  useEffect(() => { if (count <= 0) return; const t = setTimeout(() => { const n = nextCount(count); setCount(n); if (n === 0) setPlaying(true); }, 1000); return () => clearTimeout(t); }, [count]);
  useEffect(() => {
    if (!playing) return;
    const t = setTimeout(() => { const r = advance(curRef.current, vRef.current?.lines.length ?? 0); setCur(r.cur); if (!r.playing) setPlaying(false); }, cueMs(speed));
    return () => clearTimeout(t);
  }, [playing, cur, speed]);
  useEffect(() => { setPlaying(false); setCount(0); }, [v?.sha]);   // a new script never plays on by itself
  // voice-follow: the cue moves forward to the line he is saying (only forward, as on the phone)
  useListen(voice, (text) => { const n = follow(text, vRef.current?.lines ?? [], curRef.current); if (n !== curRef.current) setCur(n); }, setVoiceNote);
  // the current cue's top sits at the very top of the viewport on every cue change, script change, text-size change and text update. The offset is read from the DOM at
  // scroll time (cue rect minus the scroll node's rect plus its scrollTop), never from onLayout: react-native-web's onLayout is a ResizeObserver and does not fire when a
  // cue only MOVES (a script switch with same-size cues, a font step that changes the cues above), so cached y values went stale (the cause of the 12-12 regression).
  const lineEls = useRef<Record<number, any>>({});
  const align = useCallback((animated: boolean) => {
    const node = scroller.current?.getScrollableNode?.(), el = lineEls.current[curRef.current];
    if (!node || !el?.getBoundingClientRect) return;
    const y = el.getBoundingClientRect().top - node.getBoundingClientRect().top + node.scrollTop;
    scroller.current?.scrollTo({ y: Math.max(0, y), animated });
  }, []);
  const textKey = (v?.lines.length ?? 0) + ":" + (v?.lines.reduce((a, l) => a + l.length, 0) ?? 0);
  useLayoutEffect(() => { align(true); const r = requestAnimationFrame(() => align(false)); return () => cancelAnimationFrame(r); }, [cur, font, v?.sha, textKey, vh, align]);

  const lines = v?.lines ?? [];
  const script = v ? (v.count ? `Script ${v.pos + 1} of ${v.count}` : "Script") : "Loading";
  const hit = { dataSet: { hit: "1" } } as any;
  const links = useItemLinks(v?.id || ""), words = useWords(v?.id || "");
  return (
    <View className="flex-1" style={{ minHeight: 0 }}>
      <View className="flex-row items-center gap-3 border-b border-border px-4 py-2">
        <View className="min-w-0 flex-1"><View className="flex-row items-center gap-2"><Text className="min-w-0 shrink text-[17px] font-semibold" numberOfLines={1}>{v?.label || v?.title || "Prompter"}</Text>{!!v?.id && <Chip id={v.id} e={vs[v.id]} />}</View><Text className="text-[13px] text-muted-foreground">{script} · {cueLabel(cur, lines.length)}{playing ? " · playing" : ""}{words ? " · " + words : ""}</Text></View>
        {[[UNIVERSE + " ↗", links.universe ? links.universeUrl : ""], [FOR_PAGE + " ↗", forPageUrl(vs[v?.id || ""])], [LIVE_DEMO, links.demo], [SYSTEM_DESIGN, links.systemDesign]].filter(x => x[1]).map(([t, u]) => (
          <Pressable key={t} accessibilityRole="link" accessibilityLabel={t} onPress={() => openUrl(u)} {...({ dataSet: { hit: "1" }, title: u } as any)} className="rounded-md border border-primary px-3 py-1">
            <Text className="text-[14px] font-semibold text-primary">{t}</Text>
          </Pressable>))}
      </View>
      {!!err && <Text className="px-4 py-1 text-sm text-destructive">Cannot reach Eagle Live, retrying ({err})</Text>}
      <View className="flex-1" style={{ minHeight: 0 }} onLayout={e => { h.current = e.nativeEvent.layout.height; setVh(h.current); }}>
        <ScrollView ref={scroller} {...hit} style={[{ minHeight: 0 }, mirror ? ({ transform: [{ scaleX: -1 }] } as any) : null]} showsVerticalScrollIndicator onContentSizeChange={() => align(false)} contentContainerStyle={{ paddingTop: 8, paddingBottom: vh, paddingHorizontal: 48 }}>
          {lines.length === 0 && <Text className="text-[28px] font-semibold text-muted-foreground">{err ? "No script yet." : "Loading the script..."}</Text>}
          {lines.map((t, i) => (
            <Text key={i} ref={(r: any) => { lineEls.current[i] = r; }}
              className={cn("mb-4 font-semibold", i < cur ? "text-foreground/30" : i === cur ? "text-foreground" : "text-muted-foreground")} style={{ fontSize: font, lineHeight: font * 1.35 }}>{t}</Text>
          ))}
        </ScrollView>
        {!!v?.id && isOpen(drawer, v.id) && (
          <TimelineDrawer id={v.id} tab={drawer.tab} setTab={t => setDrawer(d => { const n = { ...d, tab: t }; saveDrawer(n); return n; })} statuses={vs}
            scripts={store.current.order.map(i => ({ id: i, label: store.current.items[i]?.label || i }))} onPick={pick} onClose={toggleDrawer} />)}
        {count > 0 && <View pointerEvents="none" className="absolute inset-0 items-center justify-center bg-background/70"><Text className="text-[96px] font-bold text-primary">{count}</Text></View>}
        {!!flash && <View className="absolute bottom-4 self-center rounded-full bg-card px-4 py-2"><Text className="text-base">{flash}</Text></View>}
      </View>
      <View {...hit} accessibilityRole="toolbar" accessibilityLabel="Prompter controls" className="flex-row flex-wrap items-center gap-x-4 gap-y-2 border-t border-border px-3 py-2">
        <Group>
          <Ctl label="Prev cue" icon="‹" hot={HOTKEY.prev} onPress={() => act("prev")} />
          <Ctl label={playing || count > 0 ? "Pause" : "Play"} icon={playing || count > 0 ? "❚❚" : "▶"} hot={HOTKEY.play} primary onPress={() => act("play")} />
          <Ctl label="Next cue" icon="›" hot={HOTKEY.next} onPress={() => act("next")} />
        </Group>
        <Group>
          <Ctl label="Prev script" icon="«" hot="Left" onPress={() => step(-1)} />
          <Ctl label="Next script" icon="»" hot="Right" onPress={() => step(1)} />
        </Group>
        <Stepper name="Speed" value={speedLabel(speed)} minus={() => act("speedDown")} plus={() => act("speedUp")} hotMinus={HOTKEY.speedDown} hotPlus={HOTKEY.speedUp} />
        <Stepper name="Text size" value={fontLabel(font)} minus={() => act("textDown")} plus={() => act("textUp")} hotMinus={HOTKEY.textDown} hotPlus={HOTKEY.textUp} />
        <Group>
          <Ctl label={mirror ? "Mirror on" : "Mirror"} icon="⇋" hot={HOTKEY.mirror} on={mirror} onPress={() => act("mirror")} />
          <Ctl label={voice ? "Voice follow on" : "Voice follow"} icon="🎙" hot="" on={voice} onPress={() => setVoice(x => !x)} />
        </Group>
        <View className="ml-auto flex-row items-center gap-2">
          {!!v?.id && !isOpen(drawer, v.id) && <Chip id={v.id} e={vs[v.id]} small />}
          <Ctl label={v?.id && isOpen(drawer, v.id) ? "Timeline open" : "Timeline"} icon={v?.id && isOpen(drawer, v.id) ? "▾" : "▴"} hot="T" on={!!v?.id && isOpen(drawer, v.id)} onPress={toggleDrawer} />
        </View>
        {voice && !!voiceNote && <Text className="text-xs text-muted-foreground">{voiceNote}</Text>}
      </View>
    </View>
  );
}

const Group = ({ children }: { children: any }) => <View className="flex-row items-center gap-1.5">{children}</View>;

/** One control: a word label (never a bare glyph), the hotkey under it, and the same text as its tooltip. */
const Ctl = ({ label, icon, hot, onPress, primary, on }: { label: string; icon: string; hot: string; onPress: () => void; primary?: boolean; on?: boolean }) => (
  <Pressable accessibilityRole="button" accessibilityLabel={label} accessibilityHint={hot ? "Hotkey " + hot : undefined} onPress={onPress} {...({ title: hot ? `${label} (${hot})` : label } as any)}
    className={cn("items-center rounded-lg border px-3 py-1.5", primary ? "border-primary bg-primary" : on ? "border-primary bg-primary/20" : "border-border bg-card")}>
    <Text className={cn("text-[13px] font-bold", primary && "text-primary-foreground")}>{icon ? icon + "  " : ""}{label}</Text>
    {!!hot && <Text className={cn("text-[10px]", primary ? "text-primary-foreground/80" : "text-muted-foreground")}>{hot}</Text>}
  </Pressable>
);

/** "Speed − 1.2× +" : two labelled buttons around the value as words ("Speed 1.2×"). */
const Stepper = ({ name, value, minus, plus, hotMinus, hotPlus }: { name: string; value: string; minus: () => void; plus: () => void; hotMinus: string; hotPlus: string }) => (
  <View className="flex-row items-center gap-1.5" accessibilityLabel={value}>
    <Ctl label={`${name} −`} icon="" hot={hotMinus} onPress={minus} />
    <Text className="min-w-[92px] text-center text-[14px] font-semibold" style={{ fontVariant: ["tabular-nums"] }}>{value}</Text>
    <Ctl label={`${name} +`} icon="" hot={hotPlus} onPress={plus} />
  </View>
);
