// Mock debrief (S4, Hello Interview's report + Google's 1-4 rubric + Final Round's re-drill): verdict, five criteria each quoting his own words,
// the delivery strip, a transcript replay with coaching pinned to the answer it is about, and the biggest gaps (max 3) with "Drill this".
// Scored once, by the server, after the last question. A model that was unreachable is said plainly and delivery numbers still show.
import { useEffect, useState } from "react";
import { Pressable, ScrollView, View } from "react-native";
import { Button } from "../components/ui/button";
import { Text } from "../components/ui/text";
import { cn } from "../lib/utils";
import { call } from "../api";
import { history, replay, topFillers, type Report, type RunRow, type Turn } from "../debrief";

type Res = { ready: boolean; report?: Report; turns?: Turn[]; venue?: string };
const Sec = ({ title, children, className }: { title: string; children: React.ReactNode; className?: string }) => (
  <View className={cn("min-w-[280px] flex-1 gap-1.5 rounded-[14px] border border-border bg-card p-3", className)}>
    <Text className="text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">{title}</Text>
    {children}
  </View>
);
const Pips = ({ n }: { n: number }) => <View className="flex-row gap-1">{[1, 2, 3, 4].map(i => <View key={i} className={cn("h-2 w-5 rounded-full", i <= n ? "bg-primary" : "bg-muted")} />)}</View>;

export default function Debrief({ runId, venue, onDrill, onClose }: { runId: string; venue: string; onDrill: (theme: string) => void; onClose: () => void }) {
  const [res, setRes] = useState<Res | null>(null), [err, setErr] = useState(""), [past, setPast] = useState<RunRow[]>([]), [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true, t: any;
    const poll = () => call(`/api/eagle-live/practice/${runId}/report`, undefined, 10000).then(j => { if (!live) return; setRes(j); if (!j.ready) t = setTimeout(poll, 2500); }).catch(e => live && setErr(String(e?.message ?? e)));
    poll();
    return () => { live = false; clearTimeout(t); };
  }, [runId, tick]);
  useEffect(() => { call("/api/eagle-live/calls/practice").then(j => setPast(j.runs ?? [])).catch(() => {}); }, [runId]);
  const rep = res?.report, h = history(past, venue);
  return (
    <ScrollView {...({ dataSet: { hit: "1" } } as any)} style={{ minHeight: 0 }} className="flex-1" contentContainerStyle={{ padding: 16, paddingBottom: 28, gap: 12 }}>
      <View className="flex-row items-center gap-3">
        <Button variant="outline" size="sm" accessibilityLabel="Back" onPress={onClose}><Text className="text-sm">Back</Text></Button>
        <Text className="min-w-0 flex-1 text-lg font-semibold">Debrief</Text>
      </View>
      {!!err && <Text className="text-xs text-destructive">{err}</Text>}
      {!res?.ready && !err && <Text className="text-muted-foreground" accessibilityLabel="Scoring">Scoring your answers...</Text>}
      {rep && (
        <>
          <View className="gap-1 rounded-[14px] border border-border bg-card p-4" accessibilityLabel="Verdict">
            {rep.scored ? (
              <>
                <Text className="text-[11px] font-semibold uppercase tracking-widest text-muted-foreground">Verdict</Text>
                <Text className="text-2xl font-bold text-primary">{rep.verdict}</Text>
                {!!rep.why && <Text className="text-[14px]">{rep.why}</Text>}
              </>
            ) : (
              <>
                <Text className="text-lg font-semibold">Not scored</Text>
                <Text className="text-[13px] text-destructive">{rep.error}</Text>
                <Button size="sm" variant="outline" accessibilityLabel="Score again" className="mt-1 self-start" onPress={() => { setRes(null); call(`/api/eagle-live/practice/${runId}/report?retry=1`).catch(() => {}).then(() => setTick(x => x + 1)); }}><Text className="text-sm font-semibold">Score again</Text></Button>
              </>
            )}
            {h.trend && <Text className="text-xs text-muted-foreground">{h.runs.length} scored mocks here: {h.runs.map(r => r.verdict).join(" > ")} ({h.trend === "up" ? "improving" : h.trend === "down" ? "slipping" : "level"})</Text>}
          </View>
          <View className="flex-row flex-wrap gap-3">
            {rep.scored && (
              <Sec title="Rubric">
                {Object.values(rep.criteria ?? {}).map(c => (
                  <View key={c.label} className="gap-0.5 border-t border-border py-1.5" accessibilityLabel={`${c.label} ${c.score} of 4`}>
                    <View className="flex-row items-center justify-between"><Text className="text-[13px] font-semibold">{c.label}</Text><Pips n={c.score} /></View>
                    {!!c.quote && <Text className="text-[13px] italic text-muted-foreground">"{c.quote}"</Text>}
                    {!!c.note && <Text className="text-[13px]">{c.note}</Text>}
                  </View>
                ))}
              </Sec>
            )}
            <Sec title="Delivery">
              <Text className="text-[13px]">{rep.delivery.answers} answers · average {rep.delivery.avg_seconds} s · {rep.delivery.wpm} words a minute</Text>
              <Text className="text-[13px]">{rep.delivery.in_band} in the 30-90 s band · {rep.delivery.too_short} short · {rep.delivery.too_long} long</Text>
              <Text className="text-[13px]">{rep.delivery.fillers.count} filler words{rep.delivery.fillers.count ? ` (${topFillers(rep.delivery.fillers.by_word)})` : ""}</Text>
            </Sec>
          </View>
          {!!rep.gaps?.length && (
            <Sec title="Biggest gaps" className="flex-none">
              {rep.gaps.map(g => (
                <View key={g.theme} className="flex-row items-center gap-3 border-t border-border py-1.5">
                  <View className="min-w-0 flex-1"><Text className="text-[13px] font-semibold">{g.theme}</Text>{!!g.note && <Text className="text-[13px] text-muted-foreground">{g.note}</Text>}</View>
                  <Button size="sm" accessibilityLabel={`Drill this: ${g.theme}`} onPress={() => onDrill(g.theme)}><Text className="text-sm font-semibold text-primary-foreground">Drill this</Text></Button>
                </View>
              ))}
            </Sec>
          )}
          <Sec title="Replay" className="flex-none">
            {replay(res!.turns ?? [], rep.moments ?? []).map((t, i) => (
              <View key={i} className="gap-0.5 border-t border-border py-1.5">
                <Text className="text-[12px] text-muted-foreground">{t.kind === "followup" ? "Follow-up" : "Question"}: {t.asked}</Text>
                <Text className="text-[13px]">{t.answer || "(nothing heard)"} <Text className="text-xs text-faint">{t.seconds} s</Text></Text>
                {t.coaching.map((m, k) => <View key={k} className="mt-1 rounded-lg bg-primary/10 p-2"><Text className="text-[12px] text-primary">{m.quote ? `"${m.quote}"` : "Better line"}</Text><Text className="text-[13px]">{m.fix}</Text></View>)}
              </View>
            ))}
          </Sec>
        </>
      )}
    </ScrollView>
  );
}
