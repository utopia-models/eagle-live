import { useEffect, useState } from "react";
import { View } from "react-native";
import { Text } from "../components/ui/text";
import { call } from "../api";
import { cn } from "../lib/utils";

type Item = { id: string; title: string; detail: string; done: boolean };
type Note = { id: number; t: number; kind: string; text: string };
const KIND: Record<string, string> = { know: "KNOW", say: "SAY", next: "NEXT", done: "DONE" };
const clock = (t: number) => { const d = new Date(t * 1000); return String(d.getHours()).padStart(2, "0") + ":" + String(d.getMinutes()).padStart(2, "0"); };
type View_ = { notes?: Note[]; plan: boolean; title?: string; goal?: string; since?: number | null; with?: string; now?: string; items?: Item[]; current?: number | null; end?: { calls_booked: number; paid_started: number; videos_recorded: number } };
const ago = (t: number) => { const m = Math.max(0, Math.round((Date.now() / 1000 - t) / 60)); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`; };
const Head = ({ children }: { children: string }) => <Text className="mt-2 text-[11px] font-bold uppercase tracking-wider text-muted-foreground">{children}</Text>;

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

// The session plan as a checklist (GET /api/vizier/session): each item checks itself from fleet signals, the first open one is lit, and the end card counts the day.
export default function Session() {
  const [v, setV] = useState<View_ | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let dead = false;
    const read = () => call("/api/vizier/session", undefined, 6000).then(d => { if (!dead) { setV(d); setErr(""); } }).catch(e => { if (!dead) setErr(String(e?.message || e)); });
    read(); const iv = setInterval(read, 10000);
    return () => { dead = true; clearInterval(iv); };
  }, []);
  if (err && !v) return <View className="p-4"><Text className="text-destructive">Cannot read the session: {err}</Text></View>;
  if (!v) return <View className="p-4"><Text className="text-muted-foreground">Reading the session…</Text></View>;
  const notes = v.notes ?? [];
  const feed = notes.length > 0 && (
    <View className="gap-1.5">
      <Head>From Eagle, newest first</Head>
      <Text className="text-[11px] text-muted-foreground">KNOW: worth knowing · SAY: words for you to say · NEXT: your next step · DONE: finished</Text>
      {notes.map(n => (
        <View key={n.id} className="flex-row items-start gap-2 rounded-xl bg-card px-3 py-2">
          <Text className="w-[38px] pt-0.5 text-[10px] font-bold text-primary">{KIND[n.kind] ?? "KNOW"}</Text>
          <Text className="flex-1 text-[14px]">{n.text}</Text>
          <Text className="pt-0.5 text-[11px] text-muted-foreground">{clock(n.t)}</Text>
        </View>
      ))}
    </View>
  );
  const items = v.items ?? [], done = items.filter(i => i.done).length;
  if (!v.plan) return <View className="gap-2 p-4"><SessionCard v={v} done={0} total={0} />{feed}</View>;
  return (
    <View className="gap-2 p-4">
      <SessionCard v={v} done={done} total={items.length} />
      {feed}
      <View className="flex-row items-baseline justify-between"><Head>The plan, in order</Head><Text className="text-[12px] text-muted-foreground">{done} of {items.length} done</Text></View>
      {items.map((it, i) => {
        const now = v.current === i;
        return (
          <View key={it.id} className={cn("flex-row items-center gap-3 rounded-xl px-3 py-2.5", now ? "bg-primary/20" : "bg-card")} style={now ? ({ boxShadow: "0 0 0 1px #81b6ff" } as any) : undefined}>
            <View className={cn("h-5 w-5 items-center justify-center rounded-full", it.done ? "bg-success" : "border border-faint")}>{it.done && <Text className="text-[12px] font-bold leading-4 text-black">✓</Text>}</View>
            <View className="flex-1"><Text className={cn("text-[14px] font-medium", it.done && "text-muted-foreground line-through")}>{it.title}</Text>{!!it.detail && <Text className="text-[12px] text-muted-foreground">{it.detail}</Text>}</View>
            {now && <Text className="text-[11px] font-bold text-primary">NOW</Text>}
          </View>
        );
      })}
      {v.end && <Head>Today so far</Head>}
      {v.end && (
        <View className=" flex-row justify-between rounded-xl bg-card px-4 py-3">
          {([["Calls booked", v.end.calls_booked], ["Paid work started", v.end.paid_started], ["Videos recorded", v.end.videos_recorded]] as const).map(([k, n]) => (
            <View key={k} className="items-center"><Text className="text-[22px] font-bold">{n}</Text><Text className="text-[11px] text-muted-foreground">{k}</Text></View>
          ))}
        </View>
      )}
    </View>
  );
}
