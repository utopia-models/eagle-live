// The script's video status chip and the production-timeline drawer (Tyler 12-14). The chip is one small shape + word; the drawer opens upward from the bottom controls
// and holds the final cut's player, the stage rows (GET /queue/timeline) and the script list with a chip on every script. Nothing here waits on the network to draw:
// the chips come from a cache the Prompter keeps, and a timeline already fetched shows at once while a fresh one loads.
import { createElement, useEffect, useRef, useState } from "react";
import { Pressable, ScrollView, View } from "react-native";
import { Text } from "./ui/text";
import { cn } from "../lib/utils";
import theme from "../theme.json";
import { call, TAILNET } from "../api";
import { NO_FINDINGS, STAGE_MARK, chipOf, chipText, findingLine, mmss, splitQueue, type Entry, type Finding, type Stage } from "../videoStatus";

const BORDER = { dim: "border-border", base: "border-border", strong: "border-primary bg-primary/20", alert: "border-destructive" } as const;
const TEXT = { dim: "text-muted-foreground", base: "text-foreground", strong: "text-foreground", alert: "text-destructive" } as const;
const media = (kind: "video" | "thumb", id: string, v?: number) => `${TAILNET}/queue/${kind}?id=${encodeURIComponent(id)}${v ? "&v=" + Math.round(v) : ""}`;

/** One chip: shape, word, and for a final cut its thumbnail and length. */
export function Chip({ id, e, small }: { id: string; e?: Entry; small?: boolean }) {
  const c = chipOf(e?.status);
  return (
    <View accessibilityLabel={"Video status: " + chipText(e)} className={cn("flex-row items-center gap-1.5 self-start rounded-full border px-2 py-0.5", BORDER[c.tone])}>
      {e?.status === "final" && e.thumb && !small ? createElement("img", { src: media("thumb", id), alt: "", style: { width: 28, height: 16, borderRadius: 3, objectFit: "cover" } }) : null}
      <Text className={cn("text-[11px] font-semibold", TEXT[c.tone])}>{c.glyph}  {chipText(e)}</Text>
    </View>
  );
}

type TL = { ok: boolean; status: string; video: { length_s?: number; thumb?: boolean } | null; stages: Stage[]; findings: Finding[]; fresh?: boolean; error?: string; read_at?: number };

/** The final cut: a plain video element (Eagle Live is excluded from screen capture), Play / Pause and the time. */
function Player({ id, length, readAt }: { id: string; length?: number; readAt?: number }) {
  const ref = useRef<any>(null);
  const [playing, setPlaying] = useState(false), [t, setT] = useState(0), [err, setErr] = useState("");
  useEffect(() => { setPlaying(false); setT(0); setErr(""); }, [id]);
  const toggle = () => { const v = ref.current; if (!v) return; if (v.paused) v.play().catch((x: any) => setErr(String(x?.message ?? x))); else v.pause(); };
  return (
    <View className="gap-1.5" style={{ width: 300 }}>
      {createElement("video", {
        ref, key: id, src: media("video", id, readAt), poster: media("thumb", id, readAt), preload: "metadata", playsInline: true, controls: false,
        onPlay: () => setPlaying(true), onPause: () => setPlaying(false), onEnded: () => setPlaying(false), onTimeUpdate: (e: any) => setT(e.currentTarget.currentTime), onError: () => setErr("the video did not load"),
        style: { width: 300, height: 169, borderRadius: 10, background: theme.background, objectFit: "contain" },
      })}
      <View className="flex-row items-center gap-2">
        <Pressable accessibilityRole="button" accessibilityLabel={playing ? "Pause the final cut" : "Play the final cut"} onPress={toggle} className="rounded-lg border border-primary bg-primary px-3 py-1" {...({ dataSet: { hit: "1" } } as any)}>
          <Text className="text-[13px] font-bold text-primary-foreground">{playing ? "❚❚  Pause" : "▶  Play"}</Text>
        </Pressable>
        <Text className="text-[12px] text-muted-foreground" style={{ fontVariant: ["tabular-nums"] }}>{mmss(t)}{length ? " / " + mmss(length) : ""}</Text>
      </View>
      {!!err && <Text className="text-[12px] text-destructive">{err}</Text>}
    </View>
  );
}

export function TimelineDrawer({ id, tab, setTab, scripts, statuses, onPick, onClose }: {
  id: string; tab: "timeline" | "scripts"; setTab: (t: "timeline" | "scripts") => void;
  scripts: { id: string; label: string }[]; statuses: Record<string, Entry>; onPick: (id: string) => void; onClose: () => void;
}) {
  const cache = useRef<Record<string, TL>>({});
  const [tl, setTl] = useState<TL | null>(cache.current[id] ?? null), [err, setErr] = useState("");
  useEffect(() => {
    setTl(cache.current[id] ?? null); setErr(""); if (!id || tab !== "timeline") return;
    let off = false;
    const get = () => call("/queue/timeline?id=" + encodeURIComponent(id), undefined, 8000).then((d: TL) => { if (off) return; cache.current[id] = d; setTl(d); setErr(""); }).catch((e: any) => { if (!off) setErr(String(e?.message ?? e)); });
    get(); const t = setInterval(get, 10000);
    return () => { off = true; clearInterval(t); };
  }, [id, tab]);
  const hit = { dataSet: { hit: "1" } } as any;
  return (
    <View {...hit} accessibilityRole="none" accessibilityLabel="Production timeline" className="absolute bottom-2 left-3 right-3 rounded-2xl border border-border" style={{ maxHeight: "72%", backgroundColor: theme.panel }}>
      <View className="flex-row items-center gap-2 border-b border-border px-3 py-1.5">
        {(["timeline", "scripts"] as const).map(k => (
          <Pressable key={k} accessibilityRole="tab" accessibilityState={{ selected: tab === k }} onPress={() => setTab(k)} className={cn("rounded-full px-3 py-1", tab === k && "bg-white/15")}>
            <Text className={cn("text-[12px] font-semibold", tab === k ? "text-foreground" : "text-muted-foreground")}>{k === "timeline" ? "Timeline" : "Scripts"}</Text>
          </Pressable>))}
        <View className="flex-1" />
        <Pressable accessibilityRole="button" accessibilityLabel="Close the timeline" onPress={onClose} {...({ title: "Close (T)" } as any)} className="rounded-full px-3 py-1"><Text className="text-[12px] font-semibold text-muted-foreground">Close · T</Text></Pressable>
      </View>
      <ScrollView style={{ minHeight: 0 }} contentContainerStyle={{ padding: 12, gap: 10 }} showsVerticalScrollIndicator>
        {tab === "scripts" ? (() => { const { queue, finished } = splitQueue(scripts, statuses, id); const open = (u: string) => { if (typeof window !== "undefined") window.open(u, "_blank", "noopener"); return; };
          return (<>
            {queue.map(s => (
              <Pressable key={s.id} accessibilityRole="button" onPress={() => onPick(s.id)} className={cn("flex-row items-center gap-3 rounded-lg px-2 py-1.5", s.id === id && "bg-white/10")}>
                <Text className="min-w-0 flex-1 text-[13px]" numberOfLines={1}>{s.label}</Text>
                <Chip id={s.id} e={statuses[s.id]} small />
              </Pressable>))}
            {finished.length > 0 && <Text className="pt-2 text-[12px] font-bold text-muted-foreground">Finished in Universe</Text>}
            {finished.map(s => (
              <Pressable key={s.id} accessibilityRole="link" onPress={() => statuses[s.id]?.url && open(statuses[s.id].url as string)} className="flex-row items-center gap-3 rounded-lg px-2 py-1.5">
                <Text className="min-w-0 flex-1 text-[13px]" numberOfLines={1}>{s.label}</Text>
                <Chip id={s.id} e={statuses[s.id]} small />
                <Text className="text-[12px] font-semibold text-primary">Universe ↗</Text>
              </Pressable>))}
          </>); })() : (
          <View className="flex-row flex-wrap gap-4">
            {tl?.video && <Player id={id} length={tl.video.length_s} readAt={tl.read_at} />}
            <View className="min-w-[280px] flex-1 gap-1.5">
              {!tl && !err && <Text className="text-[13px] text-muted-foreground">Reading the pipeline...</Text>}
              {!!err && <Text className="text-[13px] text-destructive">Cannot read the timeline ({err})</Text>}
              {tl && tl.fresh === false && <Text className="text-[12px] text-muted-foreground">The Universe pipeline did not answer; showing its last read ({tl.error}).</Text>}
              {tl?.stages.map(s => (
                <View key={s.key} className="flex-row items-start gap-2" accessibilityLabel={`${s.label}: ${s.text}`}>
                  <Text className={cn("w-[18px] text-[13px] font-bold", s.state === "held" ? "text-destructive" : s.state === "done" ? "text-foreground" : "text-muted-foreground")}>{STAGE_MARK[s.state]}</Text>
                  <Text className="w-[120px] text-[13px] font-semibold">{s.label}</Text>
                  <Text className={cn("min-w-0 flex-1 text-[13px]", s.state === "untracked" || s.state === "pending" ? "text-muted-foreground" : "text-foreground")}>{s.text}</Text>
                </View>))}
              {tl && (tl.findings.length ? (
                <View className="gap-1 pt-1"><Text className="text-[12px] font-bold text-muted-foreground">QA review, per sentence</Text>
                  {tl.findings.map((f, i) => <Text key={i} className={cn("text-[12px]", f.matches ? "text-foreground" : "text-destructive")}>{(f.matches ? "✓ " : "▲ ") + findingLine(f)}</Text>)}</View>)
                : <Text className="pt-1 text-[12px] text-muted-foreground">{NO_FINDINGS}</Text>)}
            </View>
          </View>)}
      </ScrollView>
    </View>
  );
}

