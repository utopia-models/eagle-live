import { useEffect, useState } from "react";
import { Platform, TextInput, View } from "react-native";
import { Button } from "../components/ui/button";
import { Text } from "../components/ui/text";
import { BUILD } from "../build";
import { call, onServerChange, serverBase, setServer } from "../api";
import { pairedToken } from "../pair";
import theme from "../theme.json";

// "Listening device": read-only. GET /calls/listen/check with this device's token answers 200 (paired) or 403; it never opens a call.
function usePaired(server: string) {
  const [s, setS] = useState("Checking");
  useEffect(() => {
    let dead = false;
    (async () => {
      if (!server) return !dead && setS("No server set");
      const t = await pairedToken();
      if (!t) return !dead && setS("Not paired");
      try { await call("/api/vizier/calls/listen/check", { headers: { "X-Vizier-Listen": t } }, 6000); !dead && setS("Paired"); }
      catch (e: any) { !dead && setS(e?.status === 403 ? "Not paired" : "Unknown (cannot reach Vizier)"); }
    })();
    return () => { dead = true; };
  }, [server]);
  return s;
}

// Pairing screen: which Vizier server this phone talks to. No server is built in (UTO-12644); the user types theirs here or opens a
// pairing link (vizier://pair?server=<url>&t=<token>). The web build is served by its server, so it shows the origin read-only.
function ServerField({ server }: { server: string }) {
  const [draft, setDraft] = useState(server);
  const [note, setNote] = useState("");
  useEffect(() => setDraft(server), [server]);
  const save = async (v: string) => {
    try { const n = await setServer(v); setNote(n ? "Saved" : "Cleared"); }
    catch (e: any) { setNote(String(e?.message ?? e)); }
  };
  return (
    <View className="gap-2 rounded-xl bg-card px-4 py-3">
      <Text className="text-muted-foreground">Vizier server</Text>
      <TextInput value={draft} onChangeText={setDraft} onSubmitEditing={() => save(draft)} placeholder="https://vizier.example.com" placeholderTextColor={theme.mutedForeground}
        autoCapitalize="none" autoCorrect={false} keyboardType="url" inputMode="url" accessibilityLabel="Vizier server URL"
        className="rounded-lg border border-border px-3 py-2 text-foreground" />
      <View className="flex-row items-center gap-2">
        <Button size="sm" onPress={() => save(draft)} accessibilityLabel="Save server"><Text className="font-semibold text-primary-foreground">Save</Text></Button>
        {!!server && <Button size="sm" variant="outline" onPress={() => save("")} accessibilityLabel="Clear server"><Text>Clear</Text></Button>}
        {!!note && <Text className="text-sm text-muted-foreground">{note}</Text>}
      </View>
    </View>
  );
}

export default function Settings() {
  const [server, setSrv] = useState("");
  useEffect(() => { serverBase().then(setSrv); return onServerChange(b => setSrv(b.primary)); }, []);
  const paired = usePaired(server);
  const web = Platform.OS === "web";
  const rows: [string, string][] = [["Build", BUILD.sha], ["Version", BUILD.version], ["Platform", BUILD.platform], ["Built", BUILD.builtAt || "n/a"], ...(web ? [["Vizier", server] as [string, string]] : []), ["Listening device", paired]];
  return (
    <View className="gap-3 p-4">
      {!web && <ServerField server={server} />}
      {rows.map(([k, v]) => (
        <View key={k} className="flex-row items-center justify-between rounded-xl bg-card px-4 py-3">
          <Text className="text-muted-foreground">{k}</Text>
          <Text className={k === "Listening device" ? (v === "Paired" ? "font-semibold text-success" : "font-semibold text-destructive") : "font-semibold"} selectable accessibilityLabel={k === "Build" ? "Build hash" : undefined}>{v}</Text>
        </View>
      ))}
    </View>
  );
}
