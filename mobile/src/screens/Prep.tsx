// Prep: interview packs (GET /prep, GET /prep/<venue>): each question with its STAR answer and the source line it cites. Practice mode opens from here.
import { useEffect, useState } from "react";
import { Linking, Pressable, ScrollView, View } from "react-native";
import { Text } from "../components/ui/text";
import { cn } from "../lib/utils";
import { call, TAILNET } from "../api";
import TalkToEagle from "./TalkToEagle";

type Pack = { venue: string; title: string; questions: number };
type Q = { q: string; a: string; source?: string };

export default function Prep() {
  const [packs, setPacks] = useState<Pack[] | null>(null), [venue, setVenue] = useState<string | null>(null), [qs, setQs] = useState<Q[]>([]), [err, setErr] = useState(""), [open, setOpen] = useState<number | null>(null);
  useEffect(() => { call("/api/vizier/prep").then(r => { setPacks(r.packs ?? []); setErr(""); }).catch(e => setErr(String(e?.message ?? e))); }, []);
  useEffect(() => {
    if (!venue) return;
    setQs([]); setOpen(null);
    call("/api/vizier/prep/" + venue).then(r => setQs(r.questions ?? [])).catch(e => setErr(String(e?.message ?? e)));
  }, [venue]);

  return (
    <View className="flex-1">
      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ flexGrow: 0 }} contentContainerStyle={{ gap: 8, paddingHorizontal: 16, paddingVertical: 12 }}>
        {(packs ?? []).map(p => (
          <Pressable key={p.venue} onPress={() => setVenue(p.venue)} className={cn("rounded-full border px-4 py-2", venue === p.venue ? "border-primary bg-primary/15" : "border-border")}>
            <Text className={cn("text-sm font-semibold", venue === p.venue && "text-primary")}>{p.title} · {p.questions}</Text>
          </Pressable>
        ))}
      </ScrollView>
      {!!venue && (
        <Pressable accessibilityRole="link" onPress={() => Linking.openURL(`${TAILNET}/api/vizier/practice?venue=${venue}`)} className="mx-4 mb-2 self-start rounded-full bg-primary px-4 py-2">
          <Text className="text-sm font-semibold text-primary-foreground">Practice this interview</Text>
        </Pressable>
      )}
      {!!venue && <TalkToEagle venue={venue} />}
      {!!err && <Text className="mx-4 text-xs text-destructive">{err}</Text>}
      {packs && !packs.length && !err && <Text className="mx-4 text-muted-foreground">No packs on this Vizier yet.</Text>}
      <ScrollView className="flex-1" contentContainerStyle={{ paddingHorizontal: 16, paddingBottom: 24, gap: 10 }}>
        {qs.map((x, i) => (
          <Pressable key={i} onPress={() => setOpen(open === i ? null : i)} className="rounded-2xl border border-border bg-card p-4">
            <Text className="text-[16px] font-semibold">{i + 1}. {x.q}</Text>
            {open === i && (
              <View className="mt-2 gap-2">
                <Text className="text-[15px]">{x.a}</Text>
                {!!x.source && <Pressable onPress={() => /^https?:/.test(x.source!) && Linking.openURL(x.source!)}><Text className="text-xs text-primary">SOURCE · {x.source}</Text></Pressable>}
              </View>
            )}
          </Pressable>
        ))}
        {!venue && !!packs?.length && <Text className="text-muted-foreground">Pick a venue.</Text>}
      </ScrollView>
    </View>
  );
}
