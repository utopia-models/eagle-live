import { useEffect, useState } from "react";
import { Platform, Pressable, View } from "react-native";
import { Text } from "../components/ui/text";
import { BUILD } from "../build";
import { TAILNET, call } from "../api";
import { pairedToken } from "../pair";
import { checkForUpdate, useUpdateStatus } from "../selfUpdate";

// "Listening device": read-only. GET /calls/listen/check with this device's token answers 200 (paired) or 403; it never opens a call.
function usePaired() {
  const [s, setS] = useState("Checking");
  useEffect(() => {
    let dead = false;
    (async () => {
      const t = await pairedToken();
      if (!t) return !dead && setS("Not paired");
      try { await call("/api/vizier/calls/listen/check", { headers: { "X-Vizier-Listen": t } }, 6000); !dead && setS("Paired"); }
      catch (e: any) { !dead && setS(e?.status === 403 ? "Not paired" : "Unknown (cannot reach Vizier)"); }
    })();
    return () => { dead = true; };
  }, []);
  return s;
}

export default function Settings() {
  const paired = usePaired();
  const up = useUpdateStatus();
  const rows: [string, string][] = [["Build", BUILD.sha], ["Version", BUILD.version], ["Platform", BUILD.platform], ["Built", BUILD.builtAt || "n/a"], ["Vizier", TAILNET], ["Listening device", paired]];
  if (Platform.OS === "android") rows.push(["versionCode", String(up.installed)], ["Update feed", up.feed], ["Update", up.state + (up.feedVersion ? ` · feed ${up.feedVersion}` : "")]);
  return (
    <View className="gap-3 p-4">
      {rows.map(([k, v]) => (
        <View key={k} className="flex-row items-center justify-between rounded-xl bg-card px-4 py-3">
          <Text className="text-muted-foreground">{k}</Text>
          <Text className={k === "Listening device" ? (v === "Paired" ? "font-semibold text-success" : "font-semibold text-destructive") : "font-semibold"} selectable accessibilityLabel={k === "Build" ? "Build hash" : undefined}>{v}</Text>
        </View>
      ))}
      {Platform.OS === "android" && (
        <Pressable accessibilityRole="button" accessibilityLabel="Check for update" onPress={() => checkForUpdate("tap")} className="items-center rounded-xl bg-card px-4 py-3 active:bg-white/10">
          <Text className="font-semibold">Check for update</Text>
        </Pressable>
      )}
    </View>
  );
}
