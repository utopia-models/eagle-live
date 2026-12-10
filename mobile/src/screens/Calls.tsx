// Calls: the live call, silent text. Transcript (ME / THEM) and cards {ASKED, SAY, NEXT, SOURCE}: the current card large, older cards dim.
// Never listens by itself: the Listen switch POSTs /calls/listen only when he taps it (card ba2ed8dd "Armed, you flip it").
import { useEffect, useRef, useState } from "react";
import { Linking, Pressable, ScrollView, View, useWindowDimensions } from "react-native";
import { Text } from "../components/ui/text";
import { Switch } from "../components/ui/switch";
import { Md } from "../components/Md";
import { cn } from "../lib/utils";
import { call } from "../api";
const post = (path: string, body: unknown) => call("/api/vizier" + path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
import { MODE_ORDER, clockOf, useCalls, view, type Card } from "../calls";

type Panel = "live" | "brief" | "post";

export default function Calls() {
  const { st, err, now, refresh } = useCalls();
  const v = view(st, now), wide = useWindowDimensions().width >= 900;
  const [panel, setPanel] = useState<Panel>("live"), [busy, setBusy] = useState(""), [note, setNote] = useState("");
  const trs = useRef<any>(null), seenPost = useRef(0);
  const postAt = v.post?.ended_at ?? 0;
  useEffect(() => { if (postAt && postAt !== seenPost.current) { seenPost.current = postAt; setPanel("post"); } }, [postAt]);
  useEffect(() => { if (v.active) setPanel(p => (p === "post" ? "live" : p)); }, [v.active, v.title]);
  useEffect(() => { trs.current?.scrollToEnd({ animated: false }); }, [v.lines.length]);

  const act = async (what: string, path: string, body: unknown) => { setBusy(what); setNote(""); try { await post(path, body); refresh(); } catch (e: any) { setNote(String(e?.message ?? e)); } setBusy(""); };
  const cycle = () => act("mode", "/calls/mode", { mode: MODE_ORDER[(MODE_ORDER.indexOf(v.mode) + 1) % MODE_ORDER.length] });
  const listen = (on: boolean) => { if (on && !v.active) act("listen", "/calls/listen", { title: st?.armed?.title || st?.title || "" }); };

  const transcript = (
    <ScrollView ref={trs} className="flex-1" contentContainerStyle={{ padding: 16, flexGrow: 1, justifyContent: "flex-end" }}>
      {v.lines.length === 0 && <Text className="text-lg text-muted-foreground">{v.active ? "Waiting for the call." : v.armed ? "Armed. Nothing is listening until you flip the switch." : "No call. The transcript shows here."}</Text>}
      {v.lines.map(l => (
        <Text key={l.id} className={cn("mb-2 text-[20px] leading-7", l.speaker === "ME" ? "text-primary" : "text-foreground", !l.final && "opacity-50")}>
          <Text className="text-xs font-bold tracking-widest opacity-70">{l.speaker === "ME" ? "ME  " : "THEM  "}</Text>{l.text}
        </Text>
      ))}
    </ScrollView>
  );
  const cards = (
    <ScrollView className="flex-1" contentContainerStyle={{ padding: 16 }}>
      {v.open.length === 0 && <Text className="text-lg text-muted-foreground">{v.mode === "listen" ? "Listen only: transcript and notes, no prompts." : "Cards appear here, newest on top."}</Text>}
      {v.open.map((c, i) => <CardView key={c.id} c={c} cur={i === 0} used={() => act("used", "/calls/used", { id: c.id })} />)}
      {v.usedN > 0 && <Text className="text-sm text-muted-foreground">{v.usedN} used</Text>}
    </ScrollView>
  );

  return (
    <View className="flex-1 bg-background">
      <View className="flex-row flex-wrap items-center gap-x-3 gap-y-2 border-b border-border px-4 py-2">
        <View className={cn("h-3 w-3 rounded-full", v.listening ? "bg-success" : "bg-faint")} accessibilityLabel={v.listening ? "listening" : "quiet"} />
        <Text className="min-w-0 flex-1 text-[20px] font-semibold" numberOfLines={1}>{v.title}</Text>
        <Pressable accessibilityRole="button" accessibilityLabel="Call mode" onPress={cycle} disabled={!!busy} className="rounded-full border-2 border-primary px-3 py-0.5">
          <Text className="text-[13px] font-bold uppercase tracking-widest text-primary">{v.modeLabel}</Text>
        </Pressable>
        <View className="flex-row items-center gap-2">
          <Text className={cn("text-[13px] font-bold uppercase tracking-widest", v.active ? "text-success" : "text-muted-foreground")}>{v.active ? "Listening" : v.armed ? "Armed · Listen" : "Listen"}</Text>
          <Switch checked={v.active} disabled={v.active || !!busy} onCheckedChange={listen} accessibilityLabel="Listen" />
        </View>
      </View>
      <View className="flex-row gap-2 border-b border-border px-4 py-1.5">
        {([["live", "Live"], ["brief", "Brief"], ["post", "After call"]] as [Panel, string][]).filter(([k]) => k === "live" || (k === "brief" ? !!v.brief : !!v.post)).map(([k, t]) => (
          <Pressable key={k} accessibilityRole="button" onPress={() => setPanel(k)} className={cn("rounded-md border border-border px-3 py-1", panel === k && "border-primary bg-primary")}>
            <Text className={cn("text-[13px] font-bold", panel === k ? "text-primary-foreground" : "text-muted-foreground")}>{t}</Text>
          </Pressable>
        ))}
      </View>
      {!!st?.build && (st.build.label || st.build.status) && (
        <View className="flex-row items-center gap-2 border-b border-border bg-card px-4 py-1.5" accessibilityLabel="Build lane">
          <Text className="text-xs font-bold tracking-widest text-muted-foreground">BUILD</Text>
          <Text className="flex-1 text-sm" numberOfLines={1}>{st.build.label || st.build.status}</Text>
          {!!st.build.preview_url && <Pressable onPress={() => Linking.openURL(st.build!.preview_url!)}><Text className="text-sm font-semibold text-primary">Preview</Text></Pressable>}
        </View>
      )}
      {v.dead && <View className="bg-destructive px-4 py-2"><Text className="text-center text-[18px] font-extrabold tracking-widest text-white">{v.deadMsg}</Text></View>}
      {(!!err || !!note) && <View className="px-4 py-1"><Text className="text-sm text-muted-foreground">{note || "reconnecting · " + err}</Text></View>}
      {panel === "live" && (wide
        ? <View className="flex-1 flex-row"><View className="flex-1 border-r border-border">{transcript}</View><View className="flex-1">{cards}</View></View>
        : <View className="flex-1"><View className="flex-[3]">{cards}</View><View className="flex-[2] border-t border-border">{transcript}</View></View>)}
      {panel === "brief" && <ScrollView contentContainerStyle={{ padding: 20 }}><Md md={v.brief} /></ScrollView>}
      {panel === "post" && v.post && (
        <ScrollView contentContainerStyle={{ padding: 20 }}>
          <Text className="mb-2 text-[28px] font-semibold text-primary">{(v.post.title || "Call") + " · done"}</Text>
          {!!v.post.lines && <Text className="mb-2 text-base text-muted-foreground">{v.post.lines} lines</Text>}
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

const Sec = ({ t, children }: { t: string; children: any }) => <View className="mb-4"><Text className="mb-1 text-[13px] font-bold uppercase tracking-widest text-muted-foreground">{t}</Text>{children}</View>;

function CardView({ c, cur, used }: { c: Card; cur: boolean; used: () => void }) {
  return (
    <View className={cn("mb-3 rounded-lg border border-border bg-card", cur ? "border-l-[8px] border-l-primary p-4" : "border-l-4 border-l-border p-3 opacity-50")}>
      <View className="mb-1 flex-row items-center justify-between">
        <Text className="text-xs text-muted-foreground" style={{ fontFamily: "monospace" }}>{clockOf(c.t)}</Text>
        <Pressable accessibilityRole="button" accessibilityLabel="Used" onPress={used} className={cn("rounded-md px-4 py-1", cur ? "bg-primary" : "bg-muted")}><Text className={cn("text-[15px] font-bold", cur ? "text-primary-foreground" : "text-foreground")}>Used</Text></Pressable>
      </View>
      {!!c.asked && <Text className={cn("mb-1 text-muted-foreground", cur ? "text-[20px]" : "text-base")}><Text className="text-xs font-bold tracking-widest text-primary">ASKED  </Text>{c.asked}</Text>}
      {!!c.say && <Text className={cn("mb-1 font-semibold text-foreground", cur ? "text-[34px] leading-[42px]" : "text-[18px] leading-6")}>{c.say}</Text>}
      {!!c.next && <Text className={cn("mb-1 text-muted-foreground", cur ? "text-[20px]" : "text-base")}><Text className="text-xs font-bold tracking-widest text-primary">NEXT  </Text>{c.next}</Text>}
      {cur && !!c.source && <Text className="mt-1 text-[15px] text-muted-foreground"><Text className="text-xs font-bold tracking-widest text-primary">SOURCE  </Text>{c.source}</Text>}
    </View>
  );
}
