import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AppState, LayoutChangeEvent, Pressable, ScrollView, StatusBar, StyleSheet, Text, View } from "react-native";
import { useKeepAwake } from "expo-keep-awake";
import { allScripts, enqueue, getKv, outbox, setKv, setState, type Script } from "./db";
import { syncOnce, type SyncState } from "./sync";
import { command, follow } from "./follow";
import { useListen } from "./voice";

const GOLD = "#e2b860", INK = "#0a0a09", DIM = "#8a8578", RED = "#e5484d", GREEN = "#6fbf7a";
const READ_AT = 0.14;   // the reading line: 14% from the top, closest to the lens when the phone sits under it
type Mode = "auto" | "scroll" | "tap";
const MODES: [Mode, string][] = [["auto", "Auto"], ["scroll", "Scroll"], ["tap", "Tap"]];
const clock = (ms: number) => { const s = Math.floor(ms / 1000); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };

export default function App() {
  useKeepAwake();
  const [scripts, setScripts] = useState<Script[]>([]), [total, setTotal] = useState(0);
  const [sid, setSid] = useState<string | null>(null);
  const [mode, setMode] = useState<Mode>("auto"), [font, setFont] = useState(44), [mic, setMic] = useState(true);
  const [idx, setIdx] = useState(0);
  const [net, setNet] = useState<SyncState | null>(null), [heardNote, setHeardNote] = useState("");
  const [take, setTake] = useState<{ t0: number } | null>(null), [now, setNow] = useState(Date.now()), [flash, setFlash] = useState("");
  const [h, setH] = useState(600), [w, setW] = useState(400);
  const scroller = useRef<any>(null), ys = useRef<Record<number, { y: number; h: number }>>({}), idxRef = useRef(0), ready = useRef(false);

  const script = useMemo(() => scripts.find(s => s.id === sid) ?? scripts[0] ?? null, [scripts, sid]);
  const at = script ? scripts.findIndex(s => s.id === script.id) : -1;
  const lines = script?.lines ?? [];
  idxRef.current = idx;

  const reload = useCallback(async () => { setScripts(await allScripts()); setTotal(await getKv("total", 0)); }, []);
  const sync = useCallback(async () => { const s = await syncOnce(); setNet(s); await reload(); }, [reload]);

  // boot: from SQLite with no network, then sync in the background
  useEffect(() => {
    (async () => {
      setMode(await getKv<Mode>("mode", "auto")); setFont(await getKv("font", 44)); setMic(await getKv("mic", true)); setSid(await getKv<string | null>("sid", null));
      await reload(); ready.current = true; sync();
    })();
    const t = setInterval(sync, 15000), s = AppState.addEventListener("change", st => st === "active" && sync());
    return () => { clearInterval(t); s.remove(); };
  }, []);
  useEffect(() => { if (!take) return; const t = setInterval(() => setNow(Date.now()), 500); return () => clearInterval(t); }, [take]);

  const persist = (k: string, v: unknown) => { if (ready.current) setKv(k, v); };
  const pick = (m: Mode) => { setMode(m); persist("mode", m); };
  const size = (d: number) => { const f = Math.max(24, Math.min(96, font + d)); setFont(f); persist("font", f); };
  const toMic = () => { setMic(!mic); persist("mic", !mic); };
  const go = (to: number) => { const s = scripts[to]; if (!s) return; setSid(s.id); persist("sid", s.id); setIdx(0); ys.current = {}; scroller.current?.scrollTo({ y: 0, animated: false }); };
  const say = (m: string) => { setFlash(m); setTimeout(() => setFlash(""), 2500); };

  // the take log: Start / Stop (buttons or the voice words) -> one take_log row per take, through the outbox
  const start = useCallback(() => { setTake(t => { if (t || !script) return t; setNow(Date.now()); return { t0: Date.now() }; }); }, [script]);
  const stop = useCallback(async () => {
    const t = takeRef.current; if (!t || !script) return;
    setTake(null);
    await enqueue({ kind: "take_log", script_id: script.id, sha: script.sha, t_start: t.t0, t_stop: Date.now() });
    say("take logged " + clock(Date.now() - t.t0)); setNet(n => n && { ...n, pending: n.pending + 1 }); sync();
  }, [script, sync]);
  const takeRef = useRef(take); takeRef.current = take;
  const mark = async (state: "recorded" | "redo") => {
    if (!script) return;
    await enqueue({ kind: "mark", id: script.id, state }); await setState(script.id, state); await reload(); say(state === "recorded" ? "marked recorded" : "marked redo"); sync();
  };

  // voice: Auto follows the words; every mode hears "start" and "stop"
  const lastCmd = useRef(0);
  const heard = useCallback((text: string, final: boolean) => {
    const c = command(text);
    if (c && Date.now() - lastCmd.current > 3000) { lastCmd.current = Date.now(); c === "start" ? start() : stop(); return; }
    setHeardNote(text.split(/\s+/).slice(-6).join(" "));
    if (modeRef.current === "auto") { const n = follow(text, linesRef.current, idxRef.current); if (n !== idxRef.current) setIdx(n); }
  }, [start, stop]);
  const modeRef = useRef(mode); modeRef.current = mode; const linesRef = useRef(lines); linesRef.current = lines;
  const [micNote, setMicNote] = useState("");
  useListen(mic, heard, setMicNote);

  // placing the line on the reading line (auto and tap); in scroll mode the line under the reading line is the position
  const readAt = h * READ_AT;
  const place = (i: number, animated = true) => { const l = ys.current[i]; if (l) scroller.current?.scrollTo({ y: Math.max(0, l.y - readAt), animated }); };
  useEffect(() => { if (mode !== "scroll") place(idx); }, [idx, mode, font, h, script?.id]);
  const onScroll = (e: any) => {
    if (mode !== "scroll") return;
    const y = e.nativeEvent.contentOffset.y + readAt + 4; let k = 0;
    for (const i in ys.current) if (ys.current[i].y <= y) k = Math.max(k, Number(i));
    if (k !== idxRef.current) setIdx(k);
  };
  const tap = (x: number) => setIdx(i => Math.max(0, Math.min(lines.length - 1, x < w / 3 ? i - 1 : i + 1)));

  const label = script ? script.label : "";
  const counter = script ? `${at + 1} of ${total || scripts.length}` : "no script yet";
  const state = script?.state;
  return (
    <View style={s.root}>
      <StatusBar hidden />
      <View style={s.head}>
        <Pressable style={s.nav} onPress={() => go(at - 1)}><Text style={s.navT}>◀</Text></Pressable>
        <View style={{ flex: 1 }}>
          <Text style={s.count}>{counter}{state === "recorded" ? "  ✓ recorded" : state === "redo" ? "  redo" : ""}</Text>
          <Text style={s.label} numberOfLines={1}>{label}</Text>
        </View>
        <Pressable style={s.nav} onPress={() => go(at + 1)}><Text style={s.navT}>▶</Text></Pressable>
      </View>
      <View style={s.modes}>
        {MODES.map(([m, t]) => <Pressable key={m} style={[s.mode, mode === m && s.modeOn]} onPress={() => pick(m)}><Text style={[s.modeT, mode === m && { color: INK }]}>{t}</Text></Pressable>)}
      </View>
      <View style={{ flex: 1 }} onLayout={(e: LayoutChangeEvent) => { setH(e.nativeEvent.layout.height); setW(e.nativeEvent.layout.width); }}>
        <ScrollView ref={scroller} scrollEnabled={mode === "scroll"} onScroll={onScroll} scrollEventThrottle={32} showsVerticalScrollIndicator={false}
          contentContainerStyle={{ paddingTop: readAt, paddingBottom: h * 0.8, paddingHorizontal: 18 }}>
          {lines.length === 0 && <Text style={[s.line, { fontSize: 28, color: DIM }]}>{net && !net.online ? "No script cached yet. Connect once to load the queue." : "Loading the queue..."}</Text>}
          {lines.map((t, i) => (
            <Text key={i} onLayout={e => { ys.current[i] = { y: e.nativeEvent.layout.y, h: e.nativeEvent.layout.height }; if (i === idxRef.current && mode !== "scroll") place(i, false); }}
              style={[s.line, { fontSize: font, lineHeight: font * 1.3 }, i < idx ? { opacity: 0.3 } : i === idx ? { opacity: 1, color: "#fff" } : { opacity: 0.72 }]}>{t}</Text>
          ))}
        </ScrollView>
        <View pointerEvents="none" style={[s.readline, { top: readAt }]}><View style={s.arrow} /></View>
        {mode === "tap" && <Pressable style={StyleSheet.absoluteFill} onPress={e => tap(e.nativeEvent.locationX)} />}
        {!!flash && <View style={s.flash}><Text style={s.flashT}>{flash}</Text></View>}
      </View>
      <Text style={s.status} numberOfLines={1}>
        {net ? (net.online ? "synced" : "offline") : "..."}{net && net.pending ? ` · ${net.pending} queued` : ""} · {mic ? micNote || "mic" : "mic off"}{mic && heardNote ? ` · "${heardNote}"` : ""}
      </Text>
      <View style={s.bar}>
        <Pressable style={s.small} onPress={() => size(-4)}><Text style={s.smallT}>A-</Text></Pressable>
        <Pressable style={s.small} onPress={() => size(4)}><Text style={s.smallT}>A+</Text></Pressable>
        <Pressable style={[s.small, mic && { borderColor: GOLD }]} onPress={toMic}><Text style={[s.smallT, mic && { color: GOLD }]}>Mic</Text></Pressable>
        <Pressable style={[s.rec, take && { backgroundColor: RED }]} onPress={take ? stop : start}><Text style={s.recT}>{take ? `STOP  ${clock(now - take.t0)}` : "START"}</Text></Pressable>
        <Pressable style={s.small} onPress={() => mark("redo")}><Text style={[s.smallT, { color: "#ff8a65" }]}>Redo</Text></Pressable>
        <Pressable style={s.small} onPress={() => mark("recorded")}><Text style={[s.smallT, { color: GREEN }]}>Done</Text></Pressable>
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  root: { flex: 1, backgroundColor: INK, paddingTop: 28 },
  head: { flexDirection: "row", alignItems: "center", paddingHorizontal: 8, paddingBottom: 6 },
  nav: { width: 56, height: 52, alignItems: "center", justifyContent: "center" }, navT: { color: GOLD, fontSize: 26 },
  count: { color: "#fff", fontSize: 26, fontWeight: "800", textAlign: "center" }, label: { color: GOLD, fontSize: 14, textAlign: "center" },
  modes: { flexDirection: "row", marginHorizontal: 14, marginBottom: 6, borderWidth: 1, borderColor: GOLD, borderRadius: 10, overflow: "hidden" },
  mode: { flex: 1, paddingVertical: 10, alignItems: "center" }, modeOn: { backgroundColor: GOLD }, modeT: { color: GOLD, fontSize: 17, fontWeight: "700" },
  line: { color: "#f4f1e8", fontWeight: "600", marginBottom: 14 },
  readline: { position: "absolute", left: 0, right: 0, height: 2, backgroundColor: GOLD, opacity: 0.85 },
  arrow: { position: "absolute", left: 0, top: -7, borderTopWidth: 8, borderBottomWidth: 8, borderLeftWidth: 12, borderTopColor: "transparent", borderBottomColor: "transparent", borderLeftColor: GOLD },
  flash: { position: "absolute", bottom: 16, alignSelf: "center", backgroundColor: "#222", paddingHorizontal: 16, paddingVertical: 8, borderRadius: 18 }, flashT: { color: "#fff", fontSize: 16 },
  status: { color: DIM, fontSize: 12, paddingHorizontal: 14, paddingVertical: 3 },
  bar: { flexDirection: "row", alignItems: "center", gap: 6, paddingHorizontal: 10, paddingBottom: 14, paddingTop: 4 },
  small: { minWidth: 46, height: 52, paddingHorizontal: 8, borderWidth: 1, borderColor: "#3a372f", borderRadius: 10, alignItems: "center", justifyContent: "center" }, smallT: { color: "#ddd", fontSize: 16, fontWeight: "700" },
  rec: { flex: 1, height: 52, borderRadius: 12, backgroundColor: "#2f7d46", alignItems: "center", justifyContent: "center" }, recT: { color: "#fff", fontSize: 20, fontWeight: "800" },
});
