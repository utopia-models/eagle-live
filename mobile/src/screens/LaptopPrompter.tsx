// The laptop's Prompter: the same take path as the desktop page (app/ui/app2core.js), on the one app. The script is the SERVER's speaker script (GET /speaker-script),
// the line is moved only by his keys (Up / Down), every move is POSTed to /prompter/position (the cursor Eagle and the take's row_times follow; an unchanged one is
// re-sent every 5 s), Right / Left step the queue (POST /queue/go) and a take starts and stops through OBS (/take/arm, /take/start, /take/stop). No key ever starts a take.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Pressable, ScrollView, View } from "react-native";
import { Text } from "../components/ui/text";
import { cn } from "../lib/utils";
import { call } from "../api";

type View_ = { title: string; sha: string; label: string; lines: string[]; pos: number; count: number };
const post = (path: string, body: unknown = {}, ms = 10000) => call(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) }, ms);
const flat = (d: any): View_ => ({
  title: d?.title || d?.source || "speaker script", sha: d?.sha || "", label: d?.label?.label || d?.job || "",
  lines: (d?.sections ?? []).flatMap((s: any) => (s.lines ?? []).map((l: any) => String(l.text ?? l))), pos: d?.queue?.pos ?? 0, count: d?.queue?.count ?? 0,
});

export default function LaptopPrompter() {
  const [v, setV] = useState<View_ | null>(null), [cur, setCur] = useState(0), [err, setErr] = useState(""), [font, setFont] = useState(44);
  const [recSrv, setRecSrv] = useState(false), [recLocal, setRecLocal] = useState(false), [armed, setArmed] = useState(false), [obs, setObs] = useState(true), [flash, setFlash] = useState("");
  const sha = useRef(""), curRef = useRef(0), vRef = useRef<View_ | null>(null), ys = useRef<Record<number, number>>({}), scroller = useRef<any>(null), h = useRef(600);
  curRef.current = cur; vRef.current = v;
  const say = (m: string) => { setFlash(m); setTimeout(() => setFlash(""), 2500); };

  const load = useCallback(async () => {
    try {
      const d = await call("/speaker-script", undefined, 8000), n = flat(d);
      if (n.sha !== sha.current) { sha.current = n.sha; setCur(0); ys.current = {}; }   // a new script starts on its first line; otherwise only his keys move the line
      setV(n); setErr("");
    } catch (e: any) { setErr(String(e?.message ?? e)); }
    try { const hh = await call("/health", undefined, 4000); setRecSrv(!!hh?.studio?.recording); setObs(hh?.studio?.obs_up !== false); } catch { /* the script line above says it */ }
  }, []);
  useEffect(() => { load(); const t = setInterval(load, 3000); return () => clearInterval(t); }, [load]);

  // where he is: POST /prompter/position on every move, and an unchanged one every 5 s so a restarted server learns it
  const lastBody = useRef(""), lastAt = useRef(0);
  const report = useCallback((force = false) => {
    const s = vRef.current; if (!s || !s.lines.length) return;
    const i = Math.min(curRef.current, s.lines.length - 1);
    const body = { part: 1, parts: 1, title: s.title, line: i + 1, lines: s.lines.length, text: s.lines[i] || "" }, j = JSON.stringify(body);
    if (!force && j === lastBody.current && Date.now() - lastAt.current < 5000) return;
    lastBody.current = j; lastAt.current = Date.now();
    post("/prompter/position", body, 6000).catch(() => {});
  }, []);
  useEffect(() => { report(); }, [cur, v?.sha, v?.lines.length, report]);
  useEffect(() => { const t = setInterval(() => report(), 5000); return () => clearInterval(t); }, [report]);

  const move = useCallback((d: number) => { const n = vRef.current?.lines.length ?? 0; if (n) setCur(c => Math.max(0, Math.min(n - 1, c + d))); }, []);
  const step = useCallback(async (s: 1 | -1) => {
    try { await post("/queue/go", { step: s, lite: true }); await load(); } catch (e: any) { say(String(e?.message ?? e)); }
  }, [load]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.tagName === "INPUT") return;
      if (e.key === "ArrowDown") move(1); else if (e.key === "ArrowUp") move(-1);
      else if (e.key === "ArrowRight") step(1); else if (e.key === "ArrowLeft") step(-1); else return;
      e.preventDefault();
    };
    document.addEventListener("keydown", onKey); return () => document.removeEventListener("keydown", onKey);
  }, [move, step]);
  useEffect(() => { const y = ys.current[cur]; if (y != null) scroller.current?.scrollTo({ y: Math.max(0, y - h.current * 0.14), animated: true }); }, [cur, font, v?.sha]);

  const takeDo = async (what: "arm" | "start" | "stop") => {
    try {
      const r = await post("/take/" + what, {}, 15000);
      if (what === "arm") { setArmed(true); say("armed: the take starts when you press Start"); }
      if (what === "start") { setRecLocal(true); say("recording"); }
      if (what === "stop") { setRecLocal(false); setArmed(false); say(r?.row_times ? "take saved with row times" : "take stopped"); }
    } catch (e: any) { say(String(e?.message ?? e)); }
  };

  const rec = recLocal || recSrv;   // our own Start counts at once; OBS saying it records counts too (a take started elsewhere can be stopped here)
  const lines = v?.lines ?? [];
  const counter = useMemo(() => (v ? `${v.count ? v.pos + 1 + " of " + v.count : "script"} · line ${Math.min(cur + 1, lines.length || 1)} of ${lines.length}` : "loading"), [v, cur, lines.length]);
  return (
    <View className="flex-1 bg-background">
      <View className="flex-row items-center gap-3 border-b border-border px-4 py-2">
        <View className="min-w-0 flex-1"><Text className="text-[17px] font-semibold" numberOfLines={1}>{v?.label || v?.title || "Prompter"}</Text><Text className="text-[13px] text-muted-foreground">{counter}</Text></View>
        {!obs && <Text className="text-xs font-bold text-destructive">OBS OFFLINE</Text>}
        <Btn t="Prev" onPress={() => step(-1)} /><Btn t="Next" onPress={() => step(1)} />
        <Btn t="A-" onPress={() => setFont(f => Math.max(24, f - 4))} /><Btn t="A+" onPress={() => setFont(f => Math.min(96, f + 4))} />
        {!rec && <Btn t={armed ? "Armed" : "Arm"} onPress={() => takeDo("arm")} on={armed} />}
        {!rec ? <Btn t="Start take" onPress={() => takeDo("start")} hot /> : <Btn t="Stop take" onPress={() => takeDo("stop")} hot />}
      </View>
      {!!err && <Text className="px-4 py-1 text-sm text-destructive">Cannot reach Vizier: {err}</Text>}
      <View className="flex-1" onLayout={e => { h.current = e.nativeEvent.layout.height; }}>
        <ScrollView ref={scroller} showsVerticalScrollIndicator={false} contentContainerStyle={{ paddingTop: h.current * 0.14, paddingBottom: h.current * 0.8, paddingHorizontal: 48 }}>
          {lines.length === 0 && <Text className="text-[28px] font-semibold text-muted-foreground">{err ? "No script yet." : "Loading the script..."}</Text>}
          {lines.map((t, i) => (
            <Text key={i} onLayout={e => { ys.current[i] = e.nativeEvent.layout.y; if (i === curRef.current) scroller.current?.scrollTo({ y: Math.max(0, e.nativeEvent.layout.y - h.current * 0.14), animated: false }); }}
              className={cn("mb-4 font-semibold", i < cur ? "text-foreground/30" : i === cur ? "text-foreground" : "text-muted-foreground")} style={{ fontSize: font, lineHeight: font * 1.35 }}>{t}</Text>
          ))}
        </ScrollView>
        {!!flash && <View className="absolute bottom-4 self-center rounded-full bg-card px-4 py-2"><Text className="text-base">{flash}</Text></View>}
      </View>
      <Text className="border-t border-border px-4 py-1 text-xs text-faint">Up / Down: line · Left / Right: previous / next script · a take starts only on Start take</Text>
    </View>
  );
}

const Btn = ({ t, onPress, hot, on }: { t: string; onPress: () => void; hot?: boolean; on?: boolean }) => (
  <Pressable accessibilityRole="button" accessibilityLabel={t} onPress={onPress} className={cn("rounded-md border px-3 py-1.5", hot ? "border-destructive bg-destructive/20" : on ? "border-primary bg-primary/20" : "border-border")}>
    <Text className={cn("text-[13px] font-bold", hot && "text-destructive", on && "text-primary")}>{t}</Text>
  </Pressable>
);
