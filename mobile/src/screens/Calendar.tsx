import { useCallback, useEffect, useState } from "react";
import { Linking, Platform, Pressable, ScrollView, View } from "react-native";
import { Text } from "../components/ui/text";
import { call } from "../api";
import { cn } from "../lib/utils";
import { useArrowScroll } from "../arrowScroll";
import PastCalls from "./PastCalls";
import { goTab } from "../nav";
import { until, who } from "../calendar";

type Ev = { id?: string; summary: string; start: string; end: string; all_day: boolean; time: string; now: boolean; location?: string; url?: string; join_url?: string; attendees?: string[] };
type Joined = { ok?: boolean; error?: string; join_url?: string; started?: boolean; reason?: string };
type Day = { date: string; label: string; today: boolean; events: Ev[] };
type Cal = { calendar: "ok" | "none" | "unreadable"; source: string; tz: string; from: string; to: string; days: Day[]; error?: string };

const SPANS = [[1, "Today"], [7, "Week"], [14, "2 weeks"]] as const;
const zone = () => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch { return ""; } };
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const shift = (s: string, n: number) => { const [y, m, d] = s.split("-").map(Number); return iso(new Date(y, m - 1, d + n)); };
// A meeting address opens in the browser: the desktop app's open_url command (its webview does not leave Eagle Live), the phone's Linking.
const openUrl = async (url: string) => {
  const t = Platform.OS === "web" && typeof window !== "undefined" ? (window as any).__TAURI__?.core : undefined;
  if (t) { try { await t.invoke("open_url", { url }); return; } catch {} }
  if (Platform.OS === "web" && typeof window !== "undefined") { window.open(url, "_blank", "noopener"); return; }
  await Linking.openURL(url);
};

// The Calendar tab (UTO-13896): his own calendar inside Eagle Live, read only (GET /api/eagle-live/calendar), so he never opens the calendar app.
// Today, a week or two weeks, day by day in this device's zone; ‹ › move by that span. Refreshes every minute.
// UTO-16472 (copied from Granola's "Coming up" and Cluely's meeting join): the next meeting sits on top with a countdown; every meeting with a video
// link has a Join button = POST /calendar/join (the server arms the call with the event's Prep and starts capture unless the policy bars AI for it),
// then the meeting opens and, once listening started, the Calls tab comes to the front. Who is in the meeting shows under its title.
export default function Calendar() {
  const [span, setSpan] = useState<number>(7);
  const [from, setFrom] = useState<string>(iso(new Date()));
  const [c, setC] = useState<Cal | null>(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const [tick, setTick] = useState(Date.now());
  useEffect(() => { const iv = setInterval(() => setTick(Date.now()), 15000); return () => clearInterval(iv); }, []);
  const join = useCallback(async (e: Ev) => {
    if (busy || !e.id) return;
    setBusy(e.id); setMsg("");
    try {
      const j: Joined = await call("/api/eagle-live/calendar/join", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ id: e.id }) }, 20000);
      if (j.ok === false || j.error) setMsg(j.error || "Join failed");
      else {
        const url = j.join_url || e.join_url;
        if (url) await openUrl(url);
        if (j.started) goTab("calls"); else setMsg(j.reason || "The meeting opened; listening did not start.");
      }
    } catch (x: any) { setMsg("Join failed: " + String(x?.message || x)); }
    setBusy("");
  }, [busy]);
  const read = useCallback(() => {
    const tz = zone();
    return call(`/api/eagle-live/calendar?days=${span}&from=${from}${tz ? "&tz=" + encodeURIComponent(tz) : ""}`, undefined, 20000)
      .then((d: Cal) => { setC(d); setErr(""); }).catch(e => setErr(String(e?.message || e)));
  }, [span, from]);
  useEffect(() => { let dead = false; const go = () => { if (!dead) read(); }; go(); const iv = setInterval(go, 60000); return () => { dead = true; clearInterval(iv); }; }, [read]);
  const sc = useArrowScroll();
  const today = iso(new Date());
  const count = c ? c.days.reduce((n, d) => n + d.events.length, 0) : 0;
  const next = c ? c.days.flatMap(d => d.events).find(e => !e.all_day && until(e.start, e.end, tick)) : undefined;
  return (
    <ScrollView {...sc} {...({ dataSet: { hit: "1" } } as any)} style={{ minHeight: 0 }} className="flex-1" contentContainerStyle={{ padding: 16, paddingBottom: 28, gap: 12 }}>
      <View className="flex-row items-center gap-1.5">
        {SPANS.map(([n, l]) => (
          <Pressable key={n} accessibilityRole="button" onPress={() => setSpan(n)} className={cn("rounded-full px-3 py-1", span === n ? "bg-primary" : "bg-card")}>
            <Text className={cn("text-[12px] font-semibold", span === n ? "text-primary-foreground" : "text-muted-foreground")}>{l}</Text>
          </Pressable>
        ))}
        <View className="flex-1" />
        <Pressable accessibilityRole="button" accessibilityLabel="Earlier" onPress={() => setFrom(f => shift(f, -span))} className="rounded-full bg-card px-3 py-1"><Text className="text-[13px] font-bold">‹</Text></Pressable>
        {from !== today && <Pressable accessibilityRole="button" onPress={() => setFrom(today)} className="rounded-full bg-card px-3 py-1"><Text className="text-[12px] font-semibold">Today</Text></Pressable>}
        <Pressable accessibilityRole="button" accessibilityLabel="Later" onPress={() => setFrom(f => shift(f, span))} className="rounded-full bg-card px-3 py-1"><Text className="text-[13px] font-bold">›</Text></Pressable>
      </View>
      {next ? (
        <View className={cn("flex-row items-center gap-3 rounded-xl px-3 py-2.5", next.now ? "bg-primary/20" : "bg-card")}>
          <View className="flex-1">
            <Text className="text-[11px] font-bold uppercase tracking-wide text-primary">{next.now ? "Now" : "Next"} · {until(next.start, next.end, tick)}</Text>
            <Text numberOfLines={1} className="text-[15px] font-semibold">{next.summary}</Text>
            {!!who(next.attendees) && <Text numberOfLines={1} className="text-[12px] text-muted-foreground">{who(next.attendees)}</Text>}
          </View>
          {!!next.join_url && <JoinButton busy={busy === next.id} disabled={!!busy} onPress={() => join(next)} />}
        </View>
      ) : null}
      {!!msg && <Text className="text-[12px] text-destructive">{msg}</Text>}
      {err && !c ? <Text className="text-destructive">Cannot read the calendar: {err}</Text> : null}
      {!c && !err ? <Text className="text-muted-foreground">Reading the calendar…</Text> : null}
      {c && c.calendar !== "ok" ? (
        <View className="rounded-xl bg-card px-3 py-2.5">
          <Text className="text-[13px] font-semibold">{c.calendar === "none" ? "No calendar connected" : "The calendar could not be read"}</Text>
          {!!c.error && <Text className="text-[12px] text-muted-foreground">{c.error}</Text>}
        </View>
      ) : null}
      {c && c.calendar === "ok" && count === 0 ? <Text className="text-muted-foreground">Nothing on the calendar {span === 1 ? "this day" : "in these days"}.</Text> : null}
      {c && c.days.filter(d => d.events.length || d.today || span === 1).map(d => (
        <View key={d.date} className="gap-1.5">
          <Text className={cn("text-[12px] font-bold uppercase tracking-wide", d.today ? "text-primary" : "text-muted-foreground")}>{d.today ? "Today · " : ""}{d.label}</Text>
          {d.events.length === 0 && <Text className="text-[13px] text-muted-foreground">Free</Text>}
          {d.events.map((e, i) => (
            <Pressable key={d.date + i} disabled={!e.url} onPress={() => e.url && openUrl(e.url)}
              className={cn("flex-row items-start gap-3 rounded-xl px-3 py-2.5", e.now ? "bg-primary/20" : "bg-card")}>
              <Text className="w-[92px] pt-0.5 text-[12px] font-semibold text-muted-foreground">{e.time}</Text>
              <View className="flex-1">
                <Text className="text-[14px] font-medium">{e.summary}</Text>
                {!!who(e.attendees) && <Text numberOfLines={1} className="text-[12px] text-muted-foreground">{who(e.attendees)}</Text>}
                {!!e.location && !e.join_url && <Text numberOfLines={1} className="text-[12px] text-muted-foreground">{e.location}</Text>}
              </View>
              {e.now && <Text className="pt-0.5 text-[11px] font-bold text-primary">NOW</Text>}
              {!!e.join_url && !e.all_day && Date.parse(e.end) > tick && <JoinButton busy={busy === e.id} disabled={!!busy} onPress={() => join(e)} />}
            </Pressable>
          ))}
        </View>
      ))}
      {c && <Text className="text-[11px] text-muted-foreground">Times in {c.tz} · read only</Text>}
      <PastCalls />
    </ScrollView>
  );
}

function JoinButton({ busy, disabled, onPress }: { busy: boolean; disabled: boolean; onPress: () => void }) {
  return (
    <Pressable accessibilityRole="button" accessibilityLabel="Join" disabled={disabled} onPress={onPress} className={cn("rounded-full bg-primary px-3 py-1", disabled && !busy && "opacity-50")}>
      <Text className="text-[12px] font-semibold text-primary-foreground">{busy ? "Joining…" : "Join"}</Text>
    </Pressable>
  );
}
