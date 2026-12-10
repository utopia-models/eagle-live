// One Vizier: three tabs (Calls, Prep, Prompter) and Settings, one codebase for the phone (com.utopia.vizier) and the web build the laptop's Tauri window loads.
import { useEffect, useState } from "react";
import { Platform, Pressable, View } from "react-native";
import { SafeAreaProvider, useSafeAreaInsets } from "react-native-safe-area-context";
import { Text } from "./components/ui/text";
import { cn } from "./lib/utils";
import { call } from "./api";
import { BUILD } from "./build";
import Calls from "./screens/Calls";
import Prep from "./screens/Prep";
import Prompter from "./screens/Prompter";
import Settings from "./screens/Settings";
import { usePairing } from "./pair";

export const TABS = [["calls", "Calls", Calls], ["prep", "Prep", Prep], ["prompter", "Prompter", Prompter], ["settings", "Settings", Settings]] as const;
type Id = (typeof TABS)[number][0];

export default function App() { return <SafeAreaProvider><Shell /></SafeAreaProvider>; }

function Shell() {
  const [tab, setTab] = useState<Id>("calls");
  const insets = useSafeAreaInsets();
  usePairing();
  // the desktop app's global Tab hotkey calls window.vizierTab (next panel), as on the classic page
  useEffect(() => { if (Platform.OS !== "web") return; const w = window as any; w.vizierTab = () => setTab(t => TABS[(TABS.findIndex(x => x[0] === t) + 1) % TABS.length][0]); return () => { delete w.vizierTab; }; }, []);
  // tell Vizier which tab is front and which build this is (GET /state shows app_build)
  useEffect(() => { call("/api/vizier/state/front", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ tab, build: { sha: BUILD.sha, version: BUILD.version, built_at: 0 } }) }).catch(() => {}); }, [tab]);
  const Screen = TABS.find(t => t[0] === tab)![2];
  // identical on phone and laptop: one centered column, capped width on a wide window
  return (
    <View className="flex-1 items-center bg-background" style={{ paddingTop: Platform.OS === "web" ? 0 : insets.top }}>
      <View className="w-full flex-1" style={{ maxWidth: tab === "calls" || tab === "prompter" ? 1280 : 720 }}>
        <View className="flex-1"><Screen /></View>
        <View className="flex-row border-t border-border bg-card" style={{ paddingBottom: insets.bottom }}>
          {TABS.map(([id, label]) => (
            <Pressable key={id} accessibilityRole="tab" accessibilityState={{ selected: tab === id }} onPress={() => setTab(id)} className="flex-1 items-center py-3">
              <Text className={cn("text-[13px] font-semibold", tab === id ? "text-primary" : "text-muted-foreground")}>{label}</Text>
            </Pressable>
          ))}
        </View>
      </View>
    </View>
  );
}
