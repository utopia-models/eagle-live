import { useEffect, useState } from "react";
import { View } from "react-native";
import { Text } from "../components/ui/text";
import { call } from "../api";
import { cn } from "../lib/utils";

type Item = { id: string; title: string; detail: string; done: boolean };
type View_ = { plan: boolean; title?: string; items?: Item[]; current?: number | null; end?: { calls_booked: number; paid_started: number; videos_recorded: number } };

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
  if (!v.plan) return <View className="p-4"><Text className="text-muted-foreground">No session plan yet.</Text></View>;
  const items = v.items ?? [], done = items.filter(i => i.done).length;
  return (
    <View className="gap-2 p-4">
      <View className="flex-row items-baseline justify-between"><Text className="text-[15px] font-semibold">{v.title}</Text><Text className="text-[12px] text-muted-foreground">{done} of {items.length} done</Text></View>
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
      {v.end && (
        <View className="mt-2 flex-row justify-between rounded-xl bg-card px-4 py-3">
          {([["Calls booked", v.end.calls_booked], ["Paid work started", v.end.paid_started], ["Videos recorded", v.end.videos_recorded]] as const).map(([k, n]) => (
            <View key={k} className="items-center"><Text className="text-[22px] font-bold">{n}</Text><Text className="text-[11px] text-muted-foreground">{k}</Text></View>
          ))}
        </View>
      )}
    </View>
  );
}
