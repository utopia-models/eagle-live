import { View } from "react-native";
import { Text } from "../components/ui/text";
import { BUILD } from "../build";
import { TAILNET } from "../api";

export default function Settings() {
  const rows: [string, string][] = [["Build", BUILD.sha], ["Version", BUILD.version], ["Platform", BUILD.platform], ["Built", BUILD.builtAt || "n/a"], ["Vizier", TAILNET]];
  return (
    <View className="gap-3 p-4">
      {rows.map(([k, v]) => (
        <View key={k} className="flex-row items-center justify-between rounded-xl bg-card px-4 py-3">
          <Text className="text-muted-foreground">{k}</Text>
          <Text className="font-semibold" selectable accessibilityLabel={k === "Build" ? "Build hash" : undefined}>{v}</Text>
        </View>
      ))}
    </View>
  );
}
