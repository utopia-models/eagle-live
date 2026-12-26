import { useEffect, useRef, useState } from "react";
import { Linking, Pressable, ScrollView, View } from "react-native";
import { Text } from "../components/ui/text";
import { call } from "../api";
import { cn } from "../lib/utils";
import { useArrowScroll } from "../arrowScroll";
import { rowStep } from "../arrowScrollKeys";
import Rundown from "./Rundown";
import { briefTitle, useCalls } from "../calls";
import { goTab } from "../nav";
import { cairoClock } from "../time";
import theme from "../theme.json";

type Ev = { t: number; hm: string; day?: string; kind: string; text: string; full?: string; ref?: string; link?: string };
type Line = { text: string; ref?: string; link?: string };
type Status = { doing: Line | null; next: Line[]; blocked: Line[]; source: string; at: number };
type Data = { header: string; events: Ev[]; errors?: Record<string, string>; status?: Status };
const evKey = (e: Ev) => e.t + "|" + e.text;
const open = (url?: string) => { if (url) Linking.openURL(url); };
const TAG: Record<string, string> = { send: "SENT", take: "TAKE", pr: "PR", card: "CARD" };
type Item = { id: string; title: string; detail: string; done: boolean };
const clock = (t: number) => cairoClock(t);   // Cairo time, whatever zone the device is in
type View_ = { plan: boolean; title?: string; goal?: string; since?: number | null; with?: string; now?: string; items?: Item[]; current?: number | null; end?: { calls_booked: number; paid_started: number; videos_recorded: number } };
const ago = (t: number) => { const m = Math.max(0, Math.round((Date.now() / 1000 - t) / 60)); return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`; };

// The session card on top (UTO-13900, Tyler 12-11: "the session in itself is not clear at all"): who the session is between, what you are
// working on (the plan's goal, else its title), when it started, how far along, and the step you are on now. Below it, each part says what it is.
function SessionCard({ v, done, total }: { v: View_; done: number; total: number }) {
  const what = v.plan ? (v.goal || v.title || "") : "";
  return (
    <View className="gap-1 rounded-xl bg-card px-4 py-3" style={{ boxShadow: `0 0 0 1px ${theme.primary}55` } as any}>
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


function Section({ title, note }: { title: string; note?: string }) {
  return (
    <View className="mt-3 gap-0.5 border-b border-border pb-1">
      <Text className="text-[13px] font-bold uppercase tracking-wider">{title}</Text>
      {!!note && <Text className="text-[11px] text-muted-foreground">{note}</Text>}
    </View>
  );
}

// The live status strip (Tyler 12-11 card): DOING NOW / NEXT / BLOCKED, each line with its UTO or PR number. Eagle sets it on every action
// (MCP set_session_status); with nothing set for 10 min it reads Eagle's session file, and says so. Prior art: the GitHub Actions run-status header.
function Ref({ l }: { l: Line }) {
  if (!l.ref) return null;
  return l.link
    ? <Pressable accessibilityRole="link" onPress={() => open(l.link)}><Text className="text-[12px] font-semibold text-primary">{l.ref}</Text></Pressable>
    : <Text className="text-[12px] font-semibold text-primary">{l.ref}</Text>;
}
function StatusCol({ label, tone, lines, empty }: { label: string; tone: string; lines: Line[]; empty: string }) {
  return (
    <View className="min-w-[200px] flex-1 gap-1 rounded-xl bg-card px-3 py-2.5">
      <Text className={cn("text-[11px] font-bold uppercase tracking-wider", tone)}>{label}</Text>
      {lines.length === 0 && <Text className="text-[13px] text-muted-foreground">{empty}</Text>}
      {lines.map((l, i) => (
        <View key={i} className="gap-0.5"><Text className="text-[13px]" numberOfLines={3}>{l.text}</Text><Ref l={l} /></View>
      ))}
    </View>
  );
}
function StatusStrip({ s }: { s: Status }) {
  return (
    <View className="gap-1.5">
      <View className="flex-row flex-wrap gap-2">
        <StatusCol label="Doing now" tone="text-primary" lines={s.doing ? [s.doing] : []} empty="Nothing running." />
        <StatusCol label="Next" tone="text-muted-foreground" lines={s.next} empty="Nothing queued." />
        <StatusCol label="Blocked" tone="text-destructive" lines={s.blocked} empty="Nothing blocked." />
      </View>
      <Text className="text-[11px] text-muted-foreground">{s.source}{s.source === "set by Eagle" ? ` · ${clock(s.at)}` : ""}</Text>
    </View>
  );
}

// The Session tab (Tyler 12-11): ONE line of data on top (block, window, counts, next), then the log of what happened, newest first. All of it comes
// from GET /api/eagle-live/session -> data, computed on Ra from the ledger, the take hub, merged PRs and answered cards. Up / Down move between rows, Enter (or a click) opens a row's detail, PageUp / PageDown scroll.
export default function Session() {
  const [d, setD] = useState<Data | null>(null);
  const [v, setV] = useState<View_ | null>(null);
  const [err, setErr] = useState("");
  const { st } = useCalls(), nextBrief = (st?.brief ?? "").trim();   // "Next: <brief title>" opens Prep, where every brief lives
  const [sel, setSel] = useState(""), [shown, setShown] = useState("");   // the highlighted row, and the one whose detail is open (by key: a refresh never moves them)
  const evs = d?.events ?? [], kids = useRef<Record<string, any>>({});
  const idx = evs.findIndex(e => evKey(e) === sel);
  const sc = useArrowScroll({
    // ask 10469: Up / Down scroll the page; only after a click on a row do they move between rows, and past either end they scroll again
    move: dir => {
      const i = rowStep(idx, dir, evs.length);
      if (i === null) { if (sel) { setSel(""); setShown(""); } return false; }
      const e = evs[i]; setSel(evKey(e)); setTimeout(() => kids.current[evKey(e)]?.scrollIntoView?.({ block: "nearest", behavior: "smooth" }), 0); return true;
    },
    open: () => { if (idx >= 0) setShown(h => (h === sel ? "" : sel)); },
    close: () => { if (shown) setShown(""); else setSel(""); },   // Escape: close the detail, then leave row mode
  });
  useEffect(() => {
    let dead = false;
    const read = () => call("/api/eagle-live/session", undefined, 30000).then(r => { if (!dead) { setD(r.data); setV(r); setErr(""); } }).catch(e => { if (!dead) setErr(String(e?.message || e)); });
    read(); const iv = setInterval(read, 15000);
    return () => { dead = true; clearInterval(iv); };
  }, []);
  if (err && !d) return <View className="p-4"><Text className="text-destructive">Cannot read the session: {err}</Text></View>;
  if (!d) return <View className="p-4"><Text className="text-muted-foreground">Reading the session…</Text></View>;
  return (
    <ScrollView {...sc} {...({ dataSet: { hit: "1" } } as any)} style={{ minHeight: 0 }} className="flex-1"
      contentContainerStyle={{ padding: 16, paddingBottom: 28, gap: 8 }}>
      {/* ask 10469 (Tyler 12-11: "the session in itself is not clear at all"): who and what first, then what Eagle is doing, then the day's plan, then the log, each under a heading that says what it is */}
      {v && <SessionCard v={v} done={(v.items ?? []).filter(i => i.done).length} total={(v.items ?? []).length} />}
      {d.status && <Section title="What Eagle is doing" note="live, from Eagle's last action" />}
      {d.status && <StatusStrip s={d.status} />}
      {!!nextBrief && (
        <Pressable accessibilityRole="button" accessibilityLabel="Next call brief" onPress={() => goTab("prep")} className="flex-row items-center gap-2 rounded-xl bg-card px-4 py-3 active:opacity-70">
          <Text className="min-w-0 flex-1 text-[14px]" numberOfLines={1}><Text className="font-bold text-primary">Next: </Text>{briefTitle(nextBrief, st?.title || "Next call")}</Text>
          <Text className="text-[12px] font-semibold text-primary">Prep</Text>
        </Pressable>
      )}
      <Section title="Today's plan" note="the money blocks in order; Done / Skip records the outcome" />
      <Rundown />
      <Section title="What happened" note={"newest first · " + d.header} />
      <Text className="text-[11px] text-muted-foreground">↑ ↓ scroll · click a row to open it, then ↑ ↓ move between rows · Esc back to scrolling</Text>
      {Object.keys(d.errors ?? {}).length > 0 && <Text className="text-[12px] text-destructive">Not readable now: {Object.keys(d.errors!).join(", ")}</Text>}
      {d.events.length === 0 && <Text className="text-muted-foreground">Nothing has happened in this session yet.</Text>}
      {d.events.map(e => {
        const k = evKey(e), on = sel === k, det = shown === k;
        return (
          <Pressable key={k} ref={(n: any) => { kids.current[k] = n; }} accessibilityRole="button" accessibilityState={{ selected: on, expanded: det }}
            onPress={() => { setSel(k); setShown(h => (h === k ? "" : k)); }}
            className={cn("gap-2 rounded-xl bg-card px-3 py-2 active:opacity-70", on && "border border-primary")}>
            <View className="flex-row items-start gap-2">
              <Text className="w-[44px] pt-0.5 text-[10px] font-bold text-primary">{TAG[e.kind] ?? e.kind.toUpperCase()}</Text>
              <Text className="flex-1 text-[14px]">{e.text}</Text>
              <Text className="pt-0.5 text-[11px] text-muted-foreground">{e.hm}</Text>
            </View>
            {det && (
              <View className="gap-1 border-t border-border pt-2">
                <Text className="text-[14px]">{e.full || e.text}</Text>
                <Text className="text-[12px] text-muted-foreground">{[e.day, e.hm + " Cairo"].filter(Boolean).join(" · ")}</Text>
                {!!e.ref && <Ref l={{ text: "", ref: e.ref, link: e.link }} />}
              </View>
            )}
          </Pressable>
        );
      })}
    </ScrollView>
  );
}
