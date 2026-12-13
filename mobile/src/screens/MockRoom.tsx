// Mock room (S3, Hello Interview + Final Round AI): setup sheet, then one question at a time spoken by the interviewer; the mic ring and timer show
// the answer, a thin band marks 30-90 s, and there is NO running score (the interviewer never reveals standing). The server decides each follow-up
// (max 2 per question, challenges checked against the story bank). Skip and End are the only controls. Web build only: the phone has no recorder.
import { useCallback, useEffect, useRef, useState } from "react";
import { Platform, Pressable, ScrollView, View } from "react-native";
import { Button } from "../components/ui/button";
import { Text } from "../components/ui/text";
import { cn } from "../lib/utils";
import { call, TAILNET } from "../api";
import { bandPct, CAP_S, clock, endOfAnswer, LENGTHS, MODES, nextAsk, VOICE_RMS, type Turn } from "../mock";

type Phase = "setup" | "asking" | "listening" | "thinking" | "done";
const J = (body: unknown): RequestInit => ({ method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });

async function speak(text: string) {
  try {
    const r = await fetch(`${TAILNET}/api/eagle-live/practice/tts?text=${encodeURIComponent(text)}`);
    if (!r.ok) throw 0;
    const a = new Audio(URL.createObjectURL(await r.blob()));
    await new Promise((ok, no) => { a.onended = ok; a.onerror = no; a.play().catch(no); });
    return;
  } catch { /* not pre-generated: the browser's own voice */ }
  // the browser's own voice; a box with no voices never fires onend, so the wait is bounded by the sentence's length
  if (typeof speechSynthesis !== "undefined") await new Promise<void>(ok => { const u = new SpeechSynthesisUtterance(text); u.onend = () => ok(); u.onerror = () => ok(); speechSynthesis.speak(u); setTimeout(ok, 1500 + text.split(/\s+/).length * 450); });
}

/** Records 16 kHz mono PCM until he stops talking (2.5 s of silence after speech) or 90 s; level feeds the ring. */
async function listen(stream: MediaStream, onTick: (elapsed: number, level: number) => void, stopRef: { current: boolean }): Promise<{ pcm: Int16Array; seconds: number }> {
  const ctx = new AudioContext({ sampleRate: 16000 }), src = ctx.createMediaStreamSource(stream), proc = ctx.createScriptProcessor(4096, 1, 1);
  const chunks: Int16Array[] = []; let n = 0, spoke = false, silent = 0;
  return new Promise(done => {
    proc.onaudioprocess = e => {
      const d = e.inputBuffer.getChannelData(0), o = new Int16Array(d.length); let sum = 0;
      for (let k = 0; k < d.length; k++) { sum += d[k] * d[k]; o[k] = Math.max(-1, Math.min(1, d[k])) * 32767; }
      chunks.push(o); n += d.length;
      const rms = Math.sqrt(sum / d.length), dt = d.length / ctx.sampleRate, elapsed = n / ctx.sampleRate;
      if (rms > VOICE_RMS) { spoke = true; silent = 0; } else silent += dt;
      onTick(elapsed, rms);
      const why = stopRef.current ? "silence" : endOfAnswer(spoke, silent, elapsed);
      if (why) {
        proc.disconnect(); src.disconnect(); ctx.close();
        const pcm = new Int16Array(n); let p = 0; for (const c of chunks) { pcm.set(c, p); p += c.length; }
        done({ pcm, seconds: Math.max(0, elapsed - (why === "silence" && !stopRef.current ? silent : 0)) });
      }
    };
    src.connect(proc); proc.connect(ctx.destination);
  });
}

export default function MockRoom({ venue, title, themes, onClose }: { venue: string; title: string; themes?: string[]; onClose: (runId?: string) => void }) {
  const [phase, setPhase] = useState<Phase>("setup"), [minutes, setMinutes] = useState<number>(10), [mode, setMode] = useState<string>(MODES[0]), [err, setErr] = useState("");
  const [text, setText] = useState(""), [kind, setKind] = useState("question"), [elapsed, setElapsed] = useState(0), [level, setLevel] = useState(0), [num, setNum] = useState({ i: 1, of: 0 });
  const run = useRef<{ id: string; qid: string; qs: number } | null>(null), stream = useRef<MediaStream | null>(null), stopRef = useRef(false), alive = useRef(true);
  useEffect(() => () => { alive.current = false; stream.current?.getTracks().forEach(t => t.stop()); }, []);
  const web = Platform.OS === "web" && typeof navigator !== "undefined" && !!navigator.mediaDevices;

  const ask = useCallback(async (t: string, k: string) => {
    setText(t); setKind(k); setPhase("asking"); await speak(t);
    if (!alive.current || !run.current) return;
    setPhase("listening"); setElapsed(0); stopRef.current = false;
    const { pcm, seconds } = await listen(stream.current!, (e, l) => { setElapsed(e); setLevel(l); }, stopRef);
    if (!alive.current || !run.current) return;
    setPhase("thinking");
    try {
      const r = await fetch(`${TAILNET}/api/eagle-live/practice/${run.current.id}/answer?q=${run.current.qid}`, { method: "POST", headers: { "content-type": "audio/pcm", "x-duration": String(seconds) }, body: pcm.buffer as ArrayBuffer });
      const j: Turn & { error?: string } = await r.json().catch(() => ({} as any));
      if (!r.ok) { setErr(j.error ?? "HTTP " + r.status); setPhase("listening"); return; }
      step(j);
    } catch (e: any) { setErr(String(e?.message ?? e)); }
  }, []);
  const step = (j: Turn) => {
    const n = nextAsk(j);
    if (n.kind === "done") { setPhase("done"); return; }
    if (n.qid) { run.current!.qid = n.qid; setNum(x => ({ ...x, i: x.i + 1 })); }
    ask(n.text, n.kind);
  };
  const start = async () => {
    setErr("");
    try { stream.current = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch (e: any) { setErr("Mic not available: " + (e?.message ?? e)); return; }
    try {
      const j = await call("/api/eagle-live/practice/start", J({ venue, mock: true, minutes, mode, themes }), 15000);
      run.current = { id: j.id, qid: j.asked.qid, qs: j.questions.length }; setNum({ i: 1, of: j.questions.length });
      ask(j.asked.text, "question");
    } catch (e: any) { stream.current.getTracks().forEach(t => t.stop()); setErr(String(e?.message ?? e)); }
  };
  const skip = async () => { if (!run.current) return; stopRef.current = true; try { step(await call(`/api/eagle-live/practice/${run.current.id}/skip`, J({}))); } catch (e: any) { setErr(String(e?.message ?? e)); } };
  const end = async () => { const id = run.current?.id; stopRef.current = true; alive.current = false; stream.current?.getTracks().forEach(t => t.stop()); if (id) await call(`/api/eagle-live/practice/${id}/end`, J({})).catch(() => {}); setPhase("done"); };

  const b = bandPct();
  return (
    <ScrollView {...({ dataSet: { hit: "1" } } as any)} style={{ minHeight: 0 }} className="flex-1" contentContainerStyle={{ padding: 16, paddingBottom: 28, gap: 12 }}>
      <View className="flex-row items-center gap-3">
        <Button variant="outline" size="sm" accessibilityLabel="Back" onPress={() => { stream.current?.getTracks().forEach(t => t.stop()); onClose(); }}><Text className="text-sm">Back</Text></Button>
        <Text className="min-w-0 flex-1 text-lg font-semibold" numberOfLines={1}>Mock · {title}</Text>
        {phase !== "setup" && phase !== "done" && <Text className="text-xs text-muted-foreground">Question {num.i} of {num.of}</Text>}
      </View>
      {!!err && <Text className="text-xs text-destructive">{err}</Text>}
      {phase === "setup" && (
        <View className="gap-3 rounded-[14px] border border-border bg-card p-4" accessibilityLabel="Mock setup">
          <Text className="text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">Setup</Text>
          <Text className="text-[13px] text-muted-foreground">{title} · interviewer: Eagle</Text>
          <View className="flex-row flex-wrap gap-2">{LENGTHS.map(m => <Pressable key={m} accessibilityRole="button" accessibilityLabel={`${m} minutes`} onPress={() => setMinutes(m)} className={cn("rounded-full border px-4 py-2", minutes === m ? "border-primary bg-primary/15" : "border-border")}><Text className={cn("text-sm font-semibold", minutes === m && "text-primary")}>{m} min</Text></Pressable>)}</View>
          <View className="flex-row flex-wrap gap-2">{MODES.map(m => <Pressable key={m} accessibilityRole="button" accessibilityLabel={m} onPress={() => setMode(m)} className={cn("rounded-full border px-4 py-2", mode === m ? "border-primary bg-primary/15" : "border-border")}><Text className={cn("text-sm font-semibold", mode === m && "text-primary")}>{m}</Text></Pressable>)}</View>
          {!web && <Text className="text-xs text-muted-foreground">The mock room records in the laptop window or a browser; this build has no recorder.</Text>}
          <Button disabled={!web} accessibilityLabel="Begin" className="self-start" onPress={start}><Text className="text-sm font-semibold text-primary-foreground">Begin</Text></Button>
        </View>
      )}
      {(phase === "asking" || phase === "listening" || phase === "thinking") && (
        <View className="items-center gap-4 rounded-[14px] border border-border bg-card p-5" accessibilityLabel="Mock room">
          <Text className="text-center text-xl font-semibold">{text}</Text>
          {kind === "followup" && <Text className="text-xs uppercase tracking-widest text-muted-foreground">Follow-up</Text>}
          <View className="h-24 w-24 items-center justify-center rounded-full border-2 border-primary" style={{ transform: [{ scale: 1 + Math.min(level * 6, 0.25) }], opacity: phase === "listening" ? 1 : 0.4 }} accessibilityLabel={phase === "listening" ? "Listening" : phase}>
            <Text className="text-lg font-semibold">{phase === "listening" ? clock(elapsed) : phase === "asking" ? "..." : "ok"}</Text>
          </View>
          <View className="h-1 w-full max-w-[420px] overflow-hidden rounded-full bg-muted"><View className="absolute h-1 bg-primary/40" style={{ left: `${b.from * 100}%`, right: 0 }} /><View className="h-1 bg-primary" style={{ width: `${Math.min(elapsed / CAP_S, 1) * 100}%` }} /></View>
          <Text className="text-xs text-muted-foreground">{phase === "asking" ? "Listen" : phase === "listening" ? "Answer when you are ready. Aim for 30-90 seconds." : "One moment"}</Text>
          <View className="flex-row gap-3">
            <Button variant="outline" accessibilityLabel="Skip" onPress={skip}><Text className="text-sm font-semibold">Skip</Text></Button>
            <Button variant="outline" accessibilityLabel="End" onPress={end}><Text className="text-sm font-semibold">End</Text></Button>
          </View>
        </View>
      )}
      {phase === "done" && (
        <View className="gap-3 rounded-[14px] border border-border bg-card p-4" accessibilityLabel="Mock finished">
          <Text className="text-lg font-semibold">Mock finished</Text>
          <Button className="self-start" accessibilityLabel="Close" onPress={() => onClose(run.current?.id)}><Text className="text-sm font-semibold text-primary-foreground">Close</Text></Button>
        </View>
      )}
    </ScrollView>
  );
}
