// Prep: "Talk to Eagle" = a live voice mock interview. This is only the switch and the two-sided transcript; the mic, the voice and the coaching are
// room eagle's (eagle-voice.py on the laptop, ears, Eagle's session). State = the server's read-back of the room's mode (GET /voice/talk).
import { useCallback, useEffect, useRef, useState } from "react";
import { Pressable, ScrollView, View } from "react-native";
import { Text } from "../components/ui/text";
import { cn } from "../lib/utils";
import { call } from "../api";
import { useCalls } from "../calls";
import { chipOf, speakerLabel, type TalkState } from "../talk";

export default function TalkToEagle({ venue }: { venue: string }) {
  const [s, setS] = useState<TalkState>(null), [busy, setBusy] = useState(false), scroller = useRef<any>(null);
  const { st } = useCalls();
  const read = useCallback(async () => { try { setS(await call("/api/vizier/voice/talk", undefined, 6000)); } catch (e: any) { setS({ state: "unknown", error: String(e?.message ?? e) }); } }, []);
  useEffect(() => { read(); const t = setInterval(read, 3000); return () => clearInterval(t); }, [read]);
  const chip = chipOf(s);
  const toggle = async (on: boolean) => {
    setBusy(true);
    try { setS(await call("/api/vizier/voice/talk", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ on, venue }) }, 10000)); }
    catch (e: any) { await read(); if (e?.status === 409 || e?.status === 502) setS(prev => ({ ...(prev ?? {}), state: e.status === 409 ? "refused" : "unknown", refused: e.message, error: e.message })); }
    setBusy(false);
  };
  const lines = chip.label === "LIVE" ? (st?.transcript ?? []).filter(l => l.final !== false).slice(-30) : [];
  useEffect(() => { scroller.current?.scrollToEnd?.({ animated: true }); }, [lines.length]);

  return (
    <View className="mx-4 mb-3 rounded-2xl border border-border bg-card p-3" accessibilityLabel="Talk to Eagle">
      <View className="flex-row items-center gap-3">
        <View className={cn("flex-row items-center gap-2 rounded-full px-3 py-1", chip.tone === "success" ? "bg-success/20" : chip.tone === "destructive" ? "bg-destructive/20" : "bg-muted")} accessibilityLabel={"Voice " + chip.label}>
          <View className={cn("h-2.5 w-2.5 rounded-full", chip.tone === "success" ? "bg-success" : chip.tone === "destructive" ? "bg-destructive" : "bg-faint")} />
          <Text className="text-[13px] font-bold tracking-widest">{chip.label}</Text>
        </View>
        <Text className="min-w-0 flex-1 text-sm text-muted-foreground" numberOfLines={2}>{chip.note}</Text>
        {chip.canStop
          ? <Pressable accessibilityRole="button" accessibilityLabel="Stop talking" disabled={busy} onPress={() => toggle(false)} className="rounded-full border border-border px-4 py-2"><Text className="text-sm font-semibold">Stop</Text></Pressable>
          : <Pressable accessibilityRole="button" accessibilityLabel="Talk to Eagle" disabled={busy || !chip.canStart} onPress={() => toggle(true)} className={cn("rounded-full bg-primary px-4 py-2", (busy || !chip.canStart) && "opacity-50")}><Text className="text-sm font-semibold text-primary-foreground">Talk to Eagle</Text></Pressable>}
      </View>
      {chip.label === "LIVE" && (
        <ScrollView ref={scroller} style={{ maxHeight: 220 }} className="mt-3" contentContainerStyle={{ gap: 6 }}>
          {lines.length === 0 && <Text className="text-sm text-muted-foreground">Say something. Eagle asks the first question.</Text>}
          {lines.map(l => (
            <View key={l.id} className={cn("max-w-[90%] rounded-2xl px-3 py-2", l.speaker === "ME" ? "self-end bg-primary/20" : "self-start bg-muted")}>
              <Text className="text-[11px] font-bold tracking-widest text-muted-foreground">{speakerLabel(l.speaker)}</Text>
              <Text className="text-[16px] leading-6">{l.text}</Text>
            </View>
          ))}
        </ScrollView>
      )}
    </View>
  );
}
