// Calls: the live call, silent text. Transcript (ME / THEM) and cards {ASKED, SAY, NEXT, SOURCE}: the current card large, older cards dim.
// Never listens by itself: the Listen switch POSTs /calls/listen only when he taps it (card ba2ed8dd "Armed, you flip it").
import { useEffect, useRef, useState } from "react";
import { Linking, Pressable, ScrollView, View } from "react-native";
import type { LayoutChangeEvent } from "react-native";
import { Text } from "../components/ui/text";
import { cn } from "../lib/utils";
import { call } from "../api";
import { pairedToken } from "../pair";
import { blueFill, greyFill, fadeOf } from "../lib/glass";
import { useArrowScroll } from "../arrowScroll";
const post = async (path: string, body: unknown) => {
  const t = path === "/calls/listen" ? await pairedToken() : "";   // only the Start listening tap carries the device token
  return call("/api/eagle-live" + path, { method: "POST", headers: { "content-type": "application/json", ...(t ? { "X-Eagle-Live-Listen": t } : {}) }, body: JSON.stringify(body) });
};
import { MODE_ORDER, PHASE_LABEL, briefTitle, clockOf, useCalls, view, type Card } from "../calls";

type Panel = "live" | "post";   // the brief lives in Prep ("Next call"), not here

export default function Calls() {
  const { st, err, now, lastOk, refresh } = useCalls();
  const v = view(st, now, lastOk);
  const [w, setW] = useState(0), [panel0, setPanel] = useState<Panel>("live"), [busy, setBusy] = useState(""), [note, setNote] = useState("");
  // One arrow-scroll target (UTO-14097): the transcript while a call shows, else the one panel in front. Up/Down/PageUp/PageDown, as Prep/Calendar/Session.
  const sc = useArrowScroll(), trs = sc.ref, seenPost = useRef(0);
  // A panel whose content is gone (after-call replaced by a new call) falls back to Live instead of an empty screen.
  const panel: Panel = panel0 === "post" && !v.post ? "live" : panel0;
  const postAt = v.post?.ended_at ?? 0;
  useEffect(() => { if (postAt && postAt !== seenPost.current) { seenPost.current = postAt; setPanel("post"); } }, [postAt]);
  useEffect(() => { if (v.active) setPanel(p => (p === "post" ? "live" : p)); }, [v.active, v.title]);
  useEffect(() => { trs.current?.scrollToEnd({ animated: false }); }, [v.lines.length]);
  useEffect(() => { if (!err && lastOk) setNote(""); }, [err, lastOk]);

  const act = async (what: string, path: string, body: unknown) => { setBusy(what); setNote(""); try { await post(path, body); refresh(); } catch (e: any) { setNote(String(e?.message ?? e)); } setBusy(""); };
  const cycle = () => act("mode", "/calls/mode", { mode: MODE_ORDER[(MODE_ORDER.indexOf(v.mode) + 1) % MODE_ORDER.length] });
  const wide = w >= 720;
  const listen = () => { if (!v.active) act("listen", "/calls/listen", { title: st?.armed?.title || st?.title || "" }); };

  const transcript = (
    <ScrollView {...({ dataSet: { hit: "1" } } as any)} style={{ minHeight: 0 }} {...sc} className="flex-1" contentContainerStyle={{ padding: 16, flexGrow: 1, justifyContent: "flex-end" }}>
      <Text className="mb-3 text-[11px] font-bold uppercase tracking-widest text-muted-foreground">Live transcript</Text>
      {v.lines.length === 0 && <Text className="text-lg text-muted-foreground">{v.active ? "Waiting for the call." : v.armed ? "Armed. Nothing is listening until you flip the switch." : "No call. The transcript shows here."}</Text>}
      {v.lines.map((l, i) => (
        <Text key={l.id} className={cn("mb-2.5", l.speaker === "ME" ? "text-[17px] leading-6 text-primary" : "text-[19px] leading-7 text-foreground", !l.final && "opacity-50")} style={{ opacity: l.final === false ? 0.5 : fadeOf(v.lines.length - 1 - i, 8) }}>
          <Text className="text-[11px] font-bold tracking-widest opacity-70">{l.speaker === "ME" ? "ME  " : "THEM  "}</Text>{l.text}
        </Text>
      ))}
    </ScrollView>
  );
  const cards = (
    <ScrollView {...({ dataSet: { hit: "1" } } as any)} style={{ minHeight: 0 }} className="flex-1" contentContainerStyle={{ padding: 16 }}>
      <Text className="mb-3 text-[11px] font-bold uppercase tracking-widest text-muted-foreground">Say this</Text>
      {v.open.length === 0 && <Text className="text-lg text-muted-foreground">{v.mode === "listen" ? "Listen only: transcript and notes, no prompts." : "Suggestions appear here. The newest is the big one."}</Text>}
      {v.open.slice(0, 6).map((c, i) => <CardView key={c.id} c={c} cur={i === 0} age={i} used={() => act("used", "/calls/used", { id: c.id })} />)}
      {v.usedN > 0 && <Text className="mt-1 text-sm text-muted-foreground">{v.usedN} used</Text>}
    </ScrollView>
  );

  return (
    <View className="flex-1" onLayout={(e: LayoutChangeEvent) => setW(e.nativeEvent.layout.width)}>
      <View className="gap-y-1 border-b border-border px-4 py-2">
        <View className="flex-row items-center gap-3">
          <Text className="min-w-0 flex-1 text-[20px] font-semibold" numberOfLines={1}>{v.title}</Text>
          <View className={cn("flex-row items-center gap-2 rounded-full px-3 py-1", v.stale ? "bg-muted" : v.phase === "listening" ? "bg-success/20" : v.phase === "paused" ? "bg-destructive/20" : "bg-muted")} accessibilityLabel={"State " + (v.stale ? "Reconnecting" : PHASE_LABEL[v.phase])}>
            <View className={cn("h-2.5 w-2.5 rounded-full", v.stale ? "bg-faint" : v.phase === "listening" ? "bg-success" : v.phase === "paused" ? "bg-destructive" : "bg-faint")} />
            <Text className="text-[13px] font-bold uppercase tracking-widest">{v.stale ? "Reconnecting" : PHASE_LABEL[v.phase]}</Text>
          </View>
          <Pressable accessibilityRole="button" accessibilityLabel="Call mode" onPress={cycle} disabled={!!busy} className="rounded-full border-2 border-primary px-3 py-0.5">
            <Text className="text-[13px] font-bold uppercase tracking-widest text-primary">{v.modeLabel}</Text>
          </Pressable>
        </View>
        <View className="flex-row flex-wrap items-center gap-x-4">
          {!!v.who && v.real && <Text className="text-sm text-muted-foreground">With {v.who}</Text>}
          {!!v.when && <Text className="text-sm text-muted-foreground">{v.when}</Text>}
          {v.active && <Text className="text-sm text-muted-foreground" style={{ fontFamily: "monospace" }}>{Math.floor(v.elapsed / 60)}:{String(v.elapsed % 60).padStart(2, "0")}</Text>}
          {!!v.join && <Pressable onPress={() => Linking.openURL(v.join!)}><Text className="text-sm font-semibold text-primary">Join link</Text></Pressable>}
        </View>
      </View>
      {!!v.post && <View className="flex-row gap-2 border-b border-border px-4 py-1.5">
        {([["live", "Live"], ["post", "After call"]] as [Panel, string][]).map(([k, t]) => (
          <Pressable key={k} accessibilityRole="button" onPress={() => setPanel(k)} className={cn("rounded-md border border-border px-3 py-1", panel === k && "border-transparent bg-white/15")}>
            <Text className={cn("text-[13px] font-bold", panel === k ? "text-white" : "text-muted-foreground")}>{t}</Text>
          </Pressable>
        ))}
      </View>}
      {!!st?.build && (st.build.label || st.build.status) && (
        <View className="flex-row items-center gap-2 border-b border-border bg-card px-4 py-1.5" accessibilityLabel="Build lane">
          <Text className="text-xs font-bold tracking-widest text-muted-foreground">BUILD</Text>
          <Text className="flex-1 text-sm" numberOfLines={1}>{st.build.label || st.build.status}</Text>
          {!!st.build.preview_url && <Pressable onPress={() => Linking.openURL(st.build!.preview_url!)}><Text className="text-sm font-semibold text-primary">Preview</Text></Pressable>}
        </View>
      )}
      {v.dead && <View className="bg-destructive px-4 py-2"><Text className="text-center text-[18px] font-extrabold tracking-widest text-background">{v.deadMsg}</Text></View>}
      {(!!err || !!note) && <View className="px-4 py-1"><Text className="text-sm text-muted-foreground">{note || "reconnecting · " + err}</Text></View>}
      {panel === "live" && !v.active && !v.lines.length && (
        <ScrollView {...sc} {...({ dataSet: { hit: "1" } } as any)} style={{ minHeight: 0 }} contentContainerStyle={{ padding: 20, paddingBottom: 40 }}>
          <View>
            <Text className="mb-1 text-[22px] font-semibold">{v.brief ? "Next call: " + briefTitle(v.brief, v.title) : "No call armed"}</Text>
            <Text className="text-lg text-muted-foreground">{v.brief ? "Nothing is listening. The brief is in Prep." : "Nothing is listening. When the next call is armed from the calendar, its brief shows in Prep."}</Text>
          </View>
          <Pressable accessibilityRole="button" accessibilityLabel="Start listening" onPress={listen} disabled={!!busy} className="mt-6 items-center rounded-full py-4 active:opacity-80" style={blueFill}>
            <Text className="text-[20px] font-bold text-primary-foreground">Start listening</Text>
          </Pressable>
          <Text className="mt-2 text-center text-sm text-muted-foreground">Nothing listens until you tap.{note.includes("not paired") ? "  This device is not paired yet." : ""}</Text>
        </ScrollView>
      )}
      {panel === "live" && (v.active || v.lines.length > 0) && (wide
        ? <View className="flex-1 flex-row"><View className="flex-1 border-r border-border">{transcript}</View><View className="flex-1">{cards}</View></View>
        : <View className="flex-1"><View className="flex-[3]">{cards}</View><View className="flex-[2] border-t border-border">{transcript}</View></View>)}
      {panel === "post" && v.post && (
        <ScrollView {...sc} {...({ dataSet: { hit: "1" } } as any)} style={{ minHeight: 0 }} contentContainerStyle={{ padding: 20 }}>
          <Text className="mb-2 text-[28px] font-semibold text-primary">{(v.post.title || "Call") + (postDone(v.post) ? " · done" : " · not done")}</Text>
          {!postDone(v.post) && <Text className="mb-2 text-base text-muted-foreground">{"Ended before the conversation: " + (v.post.lines ? `${v.post.lines} lines, not both sides` : "nothing was said") + ". Still to do."}</Text>}
          {postDone(v.post) && !!v.post.lines && <Text className="mb-2 text-base text-muted-foreground">{v.post.lines} lines</Text>}
          <Sec t="Summary"><Text className="text-[20px] leading-7">{v.post.summary || "No summary yet."}</Text></Sec>
          <Sec t="What they asked">{(v.post.asks ?? []).length ? (v.post.asks ?? []).map((a, i) => <Text key={i} className="mb-1 text-[20px] leading-7">• {a}</Text>) : <Text className="text-[20px]">Nothing recorded.</Text>}</Sec>
          <Sec t="Follow-up">
            <View className="self-start rounded-full border border-primary px-3 py-0.5"><Text className="text-sm font-bold uppercase tracking-widest text-primary">{v.post.followup?.status || "none"}</Text></View>
            {!!v.post.followup?.draft && <View className="mt-2 rounded-lg border border-border bg-card p-3"><Text className="text-[18px] leading-6">{v.post.followup.draft}</Text></View>}
          </Sec>
          {!!v.post.build && <Sec t="Build"><Text className="text-[20px] leading-7">{v.post.build}</Text></Sec>}
        </ScrollView>
      )}
    </View>
  );
}

// "done" only for a call that really happened (server `completed`; an old panel without it: it had lines). Tyler 12-11 (ask 9490).
export const postDone = (p: { completed?: boolean | null; lines?: number }) => (p.completed != null ? !!p.completed : (p.lines ?? 0) > 0);

const Sec = ({ t, children }: { t: string; children: any }) => <View className="mb-4"><Text className="mb-1 text-[13px] font-bold uppercase tracking-widest text-muted-foreground">{t}</Text>{children}</View>;

function CardView({ c, cur, age, used }: { c: Card; cur: boolean; age: number; used: () => void }) {
  // Final Round / LockedIn live layout: ONE big answer, older suggestions fade out step by step.
  // Auto-fit the current card so a long answer never clips below a 1080p fold while Tyler is on camera (12-19).
  const wc = (c.say ?? "").trim().split(/\s+/).filter(Boolean).length;
  const sayCls = !cur ? "text-[16px] leading-6" : wc > 85 ? "text-[17px] leading-[23px]" : wc > 60 ? "text-[20px] leading-[27px]" : wc > 45 ? "text-[23px] leading-[30px]" : "text-[27px] leading-[35px]";
  return (
    <View className={cn("mb-3 rounded-2xl", cur ? "bg-white/10 p-5" : "bg-white/5 p-3")} style={{ opacity: fadeOf(age, 4) }}>
      <View className="mb-1 flex-row items-center justify-between">
        <View className="flex-row items-center gap-2">
          <Text className="text-xs text-muted-foreground" style={{ fontFamily: "monospace" }}>{clockOf(c.t)}</Text>
          {c.kind === "followup" && <Text className="text-[10px] font-bold uppercase tracking-widest text-primary">Follow-up</Text>}
        </View>
        <Pressable accessibilityRole="button" accessibilityLabel="Used" onPress={used} className="flex-row items-center gap-1 rounded-full px-3.5 py-1" style={cur ? blueFill : greyFill}><Text className={cn("text-[13px] font-bold", cur ? "text-primary-foreground" : "text-white")}>✓ Used</Text></Pressable>
      </View>
      {!!c.asked && <Text className={cn("mb-1 text-muted-foreground", cur ? "text-[15px]" : "text-sm")} numberOfLines={cur ? 2 : 1}><Text className="text-[11px] font-bold tracking-widest text-primary">ASKED  </Text>{c.asked}</Text>}
      {!!c.say && <Text className={cn("mb-1 font-semibold text-white", sayCls)}>{c.say}</Text>}
      {!!c.next && <Text className={cn("mb-1 text-muted-foreground", cur ? "text-[17px]" : "text-sm")}><Text className="text-[11px] font-bold tracking-widest text-primary">NEXT  </Text>{c.next}</Text>}
      {cur && !!c.source && <Text className="mt-1 text-[14px] text-muted-foreground"><Text className="text-[11px] font-bold tracking-widest text-primary">SOURCE  </Text>{c.source}</Text>}
    </View>
  );
}
