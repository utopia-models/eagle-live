// Calls: the Granola notes canvas (his notes + AI notes inline) over an Otter-style live transcript drawer, with answer cards {asked, say, source},
// a build-lane status strip and the policy chip. Reads /calls/state through /calls/wait.
import { useEffect, useRef, useState } from "react";
import { Linking, Pressable, ScrollView, TextInput, View } from "react-native";
import { Text } from "../components/ui/text";
import { cn } from "../lib/utils";
import { getKv, setKv } from "../db";
import { sayList, useCalls, type Card } from "../calls";

const MODE_LABEL: Record<string, string> = { full: "Full", copilot: "Full", "listen+build": "Listen + build", "listen-only": "Notes only", "notes-only": "Notes only", practice: "Practice", brief: "Brief", off: "Off" };

export default function Calls() {
  const { st, err } = useCalls();
  const [open, setOpen] = useState(false), [notes, setNotes] = useState(""), end = useRef<any>(null);
  useEffect(() => { getKv("notes", "").then(setNotes); }, []);
  const edit = (t: string) => { setNotes(t); setKv("notes", t); };
  useEffect(() => { if (open) setTimeout(() => end.current?.scrollToEnd({ animated: false }), 50); }, [open, st?.transcript.length]);

  const mode = st?.mode ?? "off", off = mode === "off";
  const listening = !!st?.capture?.listening;
  const cards: Card[] = (st?.cards ?? []).slice(-3).reverse();
  const build = st?.build;
  const last = st?.transcript.slice(-1)[0];

  return (
    <View className="flex-1">
      <View className="flex-row items-center gap-2 px-4 pb-2 pt-3">
        <View className="flex-1"><Text className="text-lg font-semibold" numberOfLines={1}>{st?.title || (st?.active ? "Call" : "No call")}</Text></View>
        <View className={cn("rounded-full px-3 py-1", off ? "bg-destructive/20" : "bg-primary/20")} accessibilityLabel={"Policy " + mode}>
          <Text className={cn("text-xs font-semibold", off ? "text-destructive" : "text-primary")}>{MODE_LABEL[mode] ?? mode}</Text>
        </View>
        <View className={cn("h-2.5 w-2.5 rounded-full", err ? "bg-destructive" : listening ? "bg-success" : "bg-faint")} accessibilityLabel={err ? "offline" : listening ? "listening" : "not listening"} />
      </View>

      <View className="mx-4 mb-2 flex-row items-center gap-2 rounded-lg bg-card px-3 py-2" accessibilityLabel="Build lane">
        <Text className="text-xs text-muted-foreground">BUILD</Text>
        <Text className="flex-1 text-sm" numberOfLines={1}>{build?.label || build?.status || "idle"}</Text>
        {!!build?.preview_url && <Pressable onPress={() => Linking.openURL(build.preview_url!)}><Text className="text-sm font-semibold text-primary">Preview</Text></Pressable>}
      </View>
      {!!err && <Text className="mx-4 mb-2 text-xs text-destructive">Cannot reach Vizier: {err}</Text>}

      <ScrollView className="flex-1" contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 16, gap: 12 }} keyboardShouldPersistTaps="handled">
        {cards.map((c, i) => (
          <View key={c.id ?? i} className="gap-1 rounded-2xl border border-border bg-card p-4">
            {!!c.asked && <Text className="text-sm text-muted-foreground">{c.asked}</Text>}
            {sayList(c).map((s, k) => <Text key={k} className="text-[17px] font-semibold">• {s}</Text>)}
            {!!c.source && <Text className="mt-1 text-xs text-faint">SOURCE · {c.source}</Text>}
          </View>
        ))}
        {!!st?.brief && !st.active && <View className="rounded-2xl border border-border p-4"><Text className="text-xs text-muted-foreground">BRIEF</Text><Text className="mt-1 text-[15px]">{st.brief}</Text></View>}
        <View className="min-h-[200px] rounded-2xl border border-border p-4">
          <Text className="mb-1 text-xs text-muted-foreground">YOUR NOTES</Text>
          <TextInput value={notes} onChangeText={edit} multiline placeholder="Type while you talk. AI notes appear below." placeholderTextColor="#6f6d66"
            style={{ color: "#eeeeec", fontSize: 16, minHeight: 120, textAlignVertical: "top" }} />
          {!!st?.postcall?.summary && <View className="mt-3 border-t border-border pt-3"><Text className="text-xs text-primary">AI NOTES</Text><Text className="mt-1 text-[15px]">{st.postcall.summary}</Text></View>}
        </View>
      </ScrollView>

      <View className="border-t border-border bg-card">
        <Pressable onPress={() => setOpen(o => !o)} className="flex-row items-center px-4 py-3" accessibilityRole="button" accessibilityLabel="Transcript">
          <Text className="flex-1 text-sm text-muted-foreground" numberOfLines={1}>{open ? "Transcript" : last ? `${last.speaker}: ${last.text}` : "Transcript"}</Text>
          <Text className="text-sm text-primary">{open ? "Hide" : "Show"}</Text>
        </Pressable>
        {open && (
          <ScrollView ref={end} style={{ maxHeight: 260 }} contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 12, gap: 6 }}>
            {(st?.transcript ?? []).map(l => (
              <Text key={l.id} className={cn("text-[15px]", !l.final && "opacity-60")}><Text className={cn("font-semibold", l.speaker === "ME" ? "text-primary" : "text-foreground")}>{l.speaker}  </Text>{l.text}</Text>
            ))}
            {!st?.transcript.length && <Text className="text-sm text-faint">No lines yet.</Text>}
          </ScrollView>
        )}
      </View>
    </View>
  );
}
