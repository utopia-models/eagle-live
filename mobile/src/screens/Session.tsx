import { useEffect, useRef, useState } from "react";
import { ScrollView, View } from "react-native";
import { Text } from "../components/ui/text";
import { call } from "../api";
import { cn } from "../lib/utils";

type Ev = { t: number; hm: string; kind: string; text: string };
type Data = { header: string; events: Ev[]; errors?: Record<string, string> };
const TAG: Record<string, string> = { send: "SENT", take: "TAKE", pr: "PR", card: "CARD" };
const STEP = 72;

// The Session tab (Tyler 12-11): ONE line of data on top (block, window, counts, next), then the log of what happened, newest first. All of it comes
// from GET /api/vizier/session -> data, computed on Ra from the ledger, the take hub, merged PRs and answered cards. Arrow Up/Down scroll it.
export default function Session() {
  const [d, setD] = useState<Data | null>(null);
  const [err, setErr] = useState("");
  const sv = useRef<any>(null), y = useRef(0);
  useEffect(() => {
    let dead = false;
    const read = () => call("/api/vizier/session", undefined, 30000).then(r => { if (!dead) { setD(r.data); setErr(""); } }).catch(e => { if (!dead) setErr(String(e?.message || e)); });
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
