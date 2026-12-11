import { useEffect, useRef, useState } from "react";
import { ScrollView, View } from "react-native";
import { Text } from "../components/ui/text";
import { call } from "../api";
import { cn } from "../lib/utils";

type Ev = { t: number; hm: string; kind: string; text: string };
type Data = { header: string; events: Ev[]; errors?: Record<string, string> };
const TAG: Record<string, string> = { send: "SENT", take: "TAKE", pr: "PR", card: "CARD" };
const STEP = 72;
type Item = { id: string; title: string; detail: string; done: boolean };
const clock = (t: number) => { const d = new Date(t * 1000); return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0"); };
type View_ = { plan: boolean; title?: string; goal?: string; since?: number | null; with?: string; now?: string; items?: Item[]; current?: number | null; end?: { calls_booked: number; paid_started: number; videos_recorded: number } };
const ago = (t: number) => { const m = Math.max(0, Math.round((Date.now() / 1000 - t) / 60)); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`; };

// The session card on top (UTO-13900, Tyler 12-11: "the session in itself is not clear at all"): who the session is between, what you are
// working on (the plan's goal, else its title), when it started, how far along, and the step you are on now. Below it, each part says what it is.
function SessionCard({ v, done, total }: { v: View_; done: number; total: number }) {
  const what = v.plan ? (v.goal || v.title || "") : "";
  return (
    <View className="gap-1 rounded-xl bg-card px-4 py-3" style={{ boxShadow: "0 0 0 1px #81b6ff55" } as any}>
      <Text className="text-[11px] font-bold uppercase tracking-wider text-primary">Session · {v.with || "You and Agent Eagle"}</Text>
      {v.plan ? (
        <>
          <Text className="text-[17px] font-semibold">{what}</Text>
          {!!v.goal && !!v.title && v.title !== v.goal && <Text className="text-[12px] text-muted-foreground">{v.title}</Text>}
          <Text className="text-[12px] text-muted-foreground">{[v.since ? `Started ${clock(v.since)} (${ago(v.since)} ago)` : "", `${done} of ${total} steps done`].filter(Boolean).join(" · ")}</Text>
          <Text className="text-[14px]">{v.now ? <><Text className="font-bold text-primary">Now: </Text>{v.now}</> : "Every step is done."}</Text>
        </>
      ) : (
        <Text className="text-[14px] text-muted-foreground">No session running. When you and Eagle start working together, Eagle puts the goal and the steps here.</Text>
      )}
    </View>
  );
}


// The Session tab (Tyler 12-11): ONE line of data on top (block, window, counts, next), then the log of what happened, newest first. All of it comes
// from GET /api/vizier/session -> data, computed on Ra from the ledger, the take hub, merged PRs and answered cards. Arrow Up/Down scroll it.
export default function Session() {
  const [d, setD] = useState<Data | null>(null);
  const [v, setV] = useState<View_ | null>(null);
  const [err, setErr] = useState("");
  const sv = useRef<any>(null), y = useRef(0);
  useEffect(() => {
    let dead = false;
    const read = () => call("/api/vizier/session", undefined, 30000).then(r => { if (!dead) { setD(r.data); setV(r); setErr(""); } }).catch(e => { if (!dead) setErr(String(e?.message || e)); });
    read(); const iv = setInterval(read, 15000);
    return () => { dead = true; clearInterval(iv); };
  }, []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.target as HTMLElement)?.tagName === "INPUT" || e.ctrlKey || e.altKey || e.metaKey) return;
      const dy = e.key === "ArrowDown" ? STEP : e.key === "ArrowUp" ? -STEP : e.key === "PageDown" ? STEP * 5 : e.key === "PageUp" ? -STEP * 5 : 0;
      if (!dy) return;
      y.current = Math.max(0, y.current + dy); sv.current?.scrollTo({ y: y.current, animated: true }); e.preventDefault();
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, []);
  if (err && !d) return <View className="p-4"><Text className="text-destructive">Cannot read the session: {err}</Text></View>;
  if (!d) return <View className="p-4"><Text className="text-muted-foreground">Reading the session…</Text></View>;
  return (
    <ScrollView ref={sv} {...({ dataSet: { hit: "1" } } as any)} style={{ minHeight: 0 }} className="flex-1" onScroll={e => { y.current = e.nativeEvent.contentOffset.y; }} scrollEventThrottle={50}
      contentContainerStyle={{ padding: 16, paddingBottom: 28, gap: 8 }}>
      {v && <SessionCard v={v} done={(v.items ?? []).filter(i => i.done).length} total={(v.items ?? []).length} />}
      <Text className="text-[15px] font-semibold">{d.header}</Text>
      {Object.keys(d.errors ?? {}).length > 0 && <Text className="text-[12px] text-destructive">Not readable now: {Object.keys(d.errors!).join(", ")}</Text>}
      {d.events.length === 0 && <Text className="text-muted-foreground">Nothing has happened in this session yet.</Text>}
      {d.events.map((e, i) => (
        <View key={i} className="flex-row items-start gap-2 rounded-xl bg-card px-3 py-2">
          <Text className="w-[44px] pt-0.5 text-[10px] font-bold text-primary">{TAG[e.kind] ?? e.kind.toUpperCase()}</Text>
          <Text className={cn("flex-1 text-[14px]")}>{e.text}</Text>
          <Text className="pt-0.5 text-[11px] text-muted-foreground">{e.hm}</Text>
        </View>
      ))}
    </ScrollView>
  );
}
