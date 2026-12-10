import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AppState, LayoutAnimation, LayoutChangeEvent, Pressable, ScrollView, StatusBar, StyleSheet, View } from "react-native";
import { SafeAreaProvider, useSafeAreaInsets } from "react-native-safe-area-context";
import { Check, ChevronLeft, ChevronRight, RotateCcw, Type } from "lucide-react-native";
import { Text } from "../components/ui/text";
import { Button } from "../components/ui/button";
import { Switch } from "../components/ui/switch";
import { cn } from "../lib/utils";
import { useKeepAwake } from "expo-keep-awake";
import { allScripts, enqueue, getKv, outbox, setKv, setState, type Script } from "../db";
import { syncOnce, type SyncState } from "../sync";
import { command, follow } from "../follow";
import { useListen } from "../voice";

import theme from "../theme.json";
const ACCENT = theme.primary, DIM = theme.mutedForeground;
const READ_AT = 0.14;   // the reading line: 14% from the top, closest to the lens when the phone sits under it
type Mode = "auto" | "scroll" | "tap";
const MODES: [Mode, string][] = [["auto", "Auto"], ["scroll", "Scroll"], ["tap", "Tap"]];
const clock = (ms: number) => { const s = Math.floor(ms / 1000); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };

import LaptopPrompter from "./LaptopPrompter";
import { Platform, useWindowDimensions } from "react-native";
// Wide web window (the laptop): the OBS take path on the server's speaker script. The phone keeps the offline queue reader and its take log.
export default function Prompter() { const w = useWindowDimensions().width, wide = Platform.OS === "web" && w >= 720; return wide ? <LaptopPrompter /> : <Reader />; }

function Reader() {
  useKeepAwake();
  const insets = useSafeAreaInsets();
  const [tray, setTray] = useState(false), [count, setCount] = useState(0), [decide, setDecide] = useState(false);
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
  const go = (to: number) => { const s = scripts[to]; if (!s || take) return; setDecide(false); setSid(s.id); persist("sid", s.id); setIdx(0); ys.current = {}; scroller.current?.scrollTo({ y: 0, animated: false }); };
  const say = (m: string) => { setFlash(m); setTimeout(() => setFlash(""), 2500); };

  // the take log: Start (3-2-1 countdown, then the clock) / Stop (buttons or the voice words) -> one take_log row per take, through the outbox
  const start = useCallback(() => { if (takeRef.current || countRef.current || !scriptRef.current) return; setDecide(false); setCount(3); }, []);
  const stop = useCallback(async () => {
    if (countRef.current) { setCount(0); return; }
    const t = takeRef.current, sc = scriptRef.current; if (!t || !sc) return;
    setTake(null); setDecide(true);
    await enqueue({ kind: "take_log", script_id: sc.id, sha: sc.sha, t_start: t.t0, t_stop: Date.now() });
    say("take logged " + clock(Date.now() - t.t0)); setNet(n => n && { ...n, pending: n.pending + 1 }); sync();
  }, [sync]);
  const countRef = useRef(0); countRef.current = count;
  const scriptRef = useRef(script); scriptRef.current = script;
  useEffect(() => {
    if (count <= 0) return;
    const t = setTimeout(() => { if (count === 1) { setCount(0); setNow(Date.now()); setTake({ t0: Date.now() }); } else setCount(count - 1); }, 1000);
    return () => clearTimeout(t);
  }, [count]);
  useEffect(() => { if (!decide) return; const t = setTimeout(() => setDecide(false), 20000); return () => clearTimeout(t); }, [decide]);
  const takeRef = useRef(take); takeRef.current = take;
  const mark = async (state: "recorded" | "redo") => {
    if (!script) return;
    setDecide(false); await enqueue({ kind: "mark", id: script.id, state }); await setState(script.id, state); await reload(); say(state === "recorded" ? "marked recorded" : "marked redo"); sync();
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
  const rec = !!take, busy = rec || count > 0;
  const dot = !net ? "bg-faint" : !net.online ? "bg-destructive" : mic ? "bg-primary" : "bg-success";
  const statusText = `${net ? (net.online ? "synced" : "offline") : "..."}${net && net.pending ? ` · ${net.pending} queued` : ""} · ${mic ? micNote || "mic" : "mic off"}${mic && heardNote ? ` · "${heardNote}"` : ""}`;
  const toggleTray = () => setTray(t => !t);
  const onRecord = () => { LayoutAnimation.configureNext(LayoutAnimation.Presets.easeInEaseOut); (rec || count > 0) ? stop() : start(); };
  return (
    <View className="flex-1 bg-background" style={{ paddingTop: insets.top + 8, paddingBottom: insets.bottom }}>
      <StatusBar hidden />
      {!busy && (
        <View className="h-14 flex-row items-center px-2">
          <Button variant="ghost" size="icon" accessibilityLabel="Previous script" onPress={() => go(at - 1)}><ChevronLeft color={DIM} size={28} /></Button>
          <View className="flex-1 items-center">
            <View className="flex-row items-center gap-2">
              <Text className="text-[17px] font-semibold">{counter}</Text>
              {state === "redo" && <View className="rounded-full bg-primary/20 px-2 py-0.5"><Text className="text-xs font-semibold text-primary">Redo</Text></View>}
              {state === "recorded" && <Check color={ACCENT} size={16} />}
              <Pressable accessibilityLabel={statusText} hitSlop={10} onPress={() => say(statusText)} onLongPress={() => say(statusText)}><View className={cn("h-2 w-2 rounded-full", dot)} /></Pressable>
            </View>
            <Text className="text-[13px] text-muted-foreground" numberOfLines={1}>{label}</Text>
          </View>
          <Button variant="ghost" size="icon" accessibilityLabel="Next script" onPress={() => go(at + 1)}><ChevronRight color={DIM} size={28} /></Button>
        </View>
      )}
      {!busy && (
        <View className="mx-4 mb-1 flex-row items-center gap-3">
          <View className="h-8 flex-1 flex-row rounded-lg bg-card p-0.5">
            {MODES.map(([m, t]) => (
              <Pressable key={m} accessibilityRole="button" accessibilityState={{ selected: mode === m }} className={cn("flex-1 items-center justify-center rounded-md", mode === m && "bg-muted")} onPress={() => pick(m)}>
                <Text className={cn("text-[13px] font-semibold", mode === m ? "text-foreground" : "text-muted-foreground")}>{t}</Text>
              </Pressable>
            ))}
          </View>
          <Button variant={tray ? "secondary" : "ghost"} size="icon" accessibilityLabel="Text size and microphone" onPress={toggleTray}><Type color={tray ? ACCENT : DIM} size={22} /></Button>
        </View>
      )}
      <View style={{ flex: 1 }} onLayout={(e: LayoutChangeEvent) => { setH(e.nativeEvent.layout.height); setW(e.nativeEvent.layout.width); }}>
        <ScrollView ref={scroller} scrollEnabled={mode === "scroll"} onScroll={onScroll} scrollEventThrottle={32} showsVerticalScrollIndicator={false}
          contentContainerStyle={{ paddingTop: readAt, paddingBottom: h * 0.8, paddingHorizontal: 24 }}>
          {lines.length === 0 && <Text className="text-[28px] font-semibold text-muted-foreground">{net && !net.online ? "No script cached yet. Connect once to load the queue." : "Loading the queue..."}</Text>}
          {lines.map((t, i) => (
            <Text key={i} onLayout={e => { ys.current[i] = { y: e.nativeEvent.layout.y, h: e.nativeEvent.layout.height }; if (i === idxRef.current && mode !== "scroll") place(i, false); }}
              className={cn("mb-4 font-semibold", i < idx ? "text-foreground/30" : i === idx ? "text-foreground" : "text-muted-foreground")} style={{ fontSize: font, lineHeight: font * 1.35 }}>{t}</Text>
          ))}
        </ScrollView>
        <View pointerEvents="none" style={[s.readline, { top: readAt }]}><View style={s.notch} /></View>
        {mode === "tap" && <Pressable style={StyleSheet.absoluteFill} onPress={e => tap(e.nativeEvent.locationX)} />}
        {count > 0 && <View pointerEvents="none" className="absolute inset-0 items-center justify-center bg-background/70"><Text className="text-[96px] font-bold text-primary">{count}</Text></View>}
        {!!flash && <View className="absolute bottom-4 self-center rounded-full bg-card px-4 py-2"><Text className="text-base">{flash}</Text></View>}
        {tray && !busy && (
          <View className="absolute inset-x-4 bottom-2 gap-3 rounded-2xl border border-border bg-card p-4">
            <View className="flex-row items-center justify-between">
              <Text className="text-base text-muted-foreground">Text size</Text>
              <View className="flex-row items-center gap-1">
                <Button variant="outline" size="icon" accessibilityLabel="Smaller text" onPress={() => size(-4)}><Text className="text-base font-semibold">A-</Text></Button>
                <Text className="w-12 text-center text-[17px] font-semibold" style={s.mono}>{font}</Text>
                <Button variant="outline" size="icon" accessibilityLabel="Larger text" onPress={() => size(4)}><Text className="text-base font-semibold">A+</Text></Button>
              </View>
            </View>
            <View className="flex-row items-center justify-between">
              <Text className="text-base text-muted-foreground">Mic follows my voice</Text>
              <Switch checked={mic} onCheckedChange={toMic} accessibilityLabel="Mic" />
            </View>
            <Text className="text-xs text-faint" numberOfLines={2}>{statusText}</Text>
          </View>
        )}
      </View>
      <View className="items-center pb-4 pt-2">
        <Text className={cn("mb-1 h-7 text-[22px] font-semibold", !rec && "opacity-0")} style={s.mono}>{rec ? clock(now - take!.t0) : "0:00"}</Text>
        <View className="w-full flex-row items-center justify-between px-8">
          {decide ? (
            <Button variant="outline" size="default" accessibilityLabel="Redo" onPress={() => mark("redo")}><RotateCcw color={ACCENT} size={20} /><Text className="font-semibold text-primary">Redo</Text></Button>
          ) : (
            <Button variant="ghost" size="icon" accessibilityLabel="Redo" disabled={busy} onPress={() => mark("redo")}><RotateCcw color={DIM} size={26} /></Button>
          )}
          <Pressable accessibilityRole="button" accessibilityLabel={rec ? "Stop take" : "Start take"} onPress={onRecord} className="h-[72px] w-[72px] items-center justify-center rounded-full border-4 border-foreground active:opacity-80">
            <View className={cn("bg-destructive", rec ? "h-7 w-7 rounded-md" : "h-[54px] w-[54px] rounded-full")} />
          </Pressable>
          {decide ? (
            <Button variant="default" size="default" accessibilityLabel="Done" onPress={() => mark("recorded")}><Check color={theme.primaryForeground} size={20} /><Text className="font-semibold text-primary-foreground">Done</Text></Button>
          ) : (
            <Button variant="ghost" size="icon" accessibilityLabel="Done" disabled={busy} onPress={() => mark("recorded")}><Check color={DIM} size={26} /></Button>
          )}
        </View>
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  readline: { position: "absolute", left: 0, right: 0, height: 1, backgroundColor: theme.primary + "66" },
  notch: { position: "absolute", left: 0, top: -3, width: 6, height: 7, backgroundColor: ACCENT, borderTopRightRadius: 3, borderBottomRightRadius: 3 },
  mono: { fontFamily: "monospace", fontVariant: ["tabular-nums"] },
});
