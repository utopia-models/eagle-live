// One Vizier: three tabs (Calls, Prep, Prompter) and Settings, one codebase for the phone (com.utopia.vizier) and the web build the laptop's Tauri window loads.
import { useEffect, useState } from "react";
import { Image, Platform, Pressable, View } from "react-native";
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
import { useSelfUpdate } from "./selfUpdate";
import theme from "./theme.json";
import { glass, greyFill } from "./lib/glass";
import { isDesktop, useHitRects, useInteract, winCtl } from "./desktop";

export const TABS = [["calls", "Calls", Calls], ["prep", "Prep", Prep], ["prompter", "Prompter", Prompter], ["settings", "Settings", Settings]] as const;
type Id = (typeof TABS)[number][0];

const ds = (o: Record<string, string>) => ({ dataSet: o }) as any;   // react-native-web data-* attributes

export default function App() { return <SafeAreaProvider><Shell /></SafeAreaProvider>; }

function Shell() {
  const [tab, setTab] = useState<Id>("calls");
  const insets = useSafeAreaInsets();
  usePairing();
  useSelfUpdate();   // T-005530: version.json on launch and every 6 h; a higher versionCode is installed through the PackageInstaller
  // the desktop app's global Tab hotkey calls window.vizierTab (next panel), as on the classic page
  useEffect(() => { if (Platform.OS !== "web") return; const w = window as any; w.vizierTab = () => setTab(t => TABS[(TABS.findIndex(x => x[0] === t) + 1) % TABS.length][0]); return () => { delete w.vizierTab; }; }, []);
  // tell Vizier which tab is front and which build this is (GET /state shows app_build)
  useEffect(() => { call("/api/vizier/state/front", { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ tab, build: { sha: BUILD.sha, version: BUILD.version, built_at: 0 } }) }).catch(() => {}); }, [tab]);
  const Screen = TABS.find(t => t[0] === tab)![2];
  useHitRects();
  const interact = useInteract();
  const [menu, setMenu] = useState(false);
  const desk = isDesktop();
  // Cluely's shape: a pill (logo, tabs, menu) and ONE glass card under it, 6 px apart. It fills the window: no width cap, no bars (Tyler 12-10).
  return (
    <View className="flex-1 bg-background" style={{ paddingTop: (Platform.OS === "web" ? 0 : insets.top) + 6, paddingBottom: insets.bottom + 6, paddingHorizontal: 6, gap: 6 }}>
      <View {...ds({ hit: "1", tauriDragRegion: "" })} className="h-[50px] flex-row items-center gap-1 rounded-full pl-3 pr-2" style={glass}>
        <View {...ds({ tauriDragRegion: "" })} className="mr-1 h-[26px] w-[26px] overflow-hidden rounded-[7px]"><Image source={require("../assets/icon.png")} accessibilityLabel="Vizier" style={{ width: 26, height: 26 }} /></View>
        <View accessibilityRole="tablist" className="flex-1 flex-row items-center">
          {TABS.map(([id, label]) => (
            <Pressable key={id} accessibilityRole="tab" accessibilityState={{ selected: tab === id }} onPress={() => setTab(id)} className={cn("rounded-full px-3 py-1.5", tab === id && "bg-white/15")}>
              <Text className={cn("text-[12px] font-medium", tab === id ? "text-white" : "text-white/75")}>{label}</Text>
            </Pressable>
          ))}
        </View>
        {desk && interact !== null && <Text className="mr-1 text-[11px] text-muted-foreground">{interact ? "Interact · Alt+C" : "Click-through · Alt+C"}</Text>}
        {desk && (
          <Pressable accessibilityRole="button" accessibilityLabel="Menu" onPress={() => setMenu(m => !m)} className="h-8 w-8 items-center justify-center rounded-full" style={greyFill}><Text className="text-[16px] font-bold leading-4 text-white">⋯</Text></Pressable>
        )}
      </View>
      {menu && desk && (
        <View {...ds({ hit: "1" })} className="absolute right-[10px] top-[62px] z-50 w-56 rounded-2xl p-1.5" style={glass}>
          {([["Hide Vizier", "Alt+V", () => winCtl("close")], [interact === true ? "Back to click-through" : "Interact (click Vizier)", "Alt+C", () => winCtl("interact")], ["Quit Vizier", "", () => winCtl("quit")]] as const).map(([l, k, f]) => (
            <Pressable key={l} accessibilityRole="button" onPress={() => { setMenu(false); f(); }} className="flex-row items-center justify-between rounded-xl px-3 py-2.5 active:bg-white/10"><Text className="text-[13px] font-medium">{l}</Text><Text className="text-[11px] text-muted-foreground">{k}</Text></Pressable>
          ))}
        </View>
      )}
      <View className="flex-1 overflow-hidden rounded-[22px]" style={{ ...glass, backgroundColor: theme.panel }}><Screen /></View>
    </View>
  );
}
