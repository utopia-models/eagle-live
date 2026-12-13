// Device pairing for the Start listening tap. The server holds DATA/listen.token; a device stores it once (app-private storage: localStorage on the web,
// the app's own SQLite on the phone) and sends it as X-Eagle-Live-Listen. Pair by opening /app/?pair=<token> or eagle-live://pair?t=<token>.
import { useEffect } from "react";
import { Linking, Platform } from "react-native";
import { getKv, setKv } from "./db";

export const pairedToken = () => getKv<string>("listen_token", "");
const take = async (url?: string | null) => {
  const m = url && url.match(/[?&](?:pair|t)=([A-Za-z0-9_-]{16,})/);
  if (m) await setKv("listen_token", m[1]);
  return !!m;
};

export function usePairing() {
  useEffect(() => {
    if (Platform.OS === "web") {
      take(window.location.search).then(ok => { if (ok) window.history.replaceState(null, "", window.location.pathname); });
      return;
    }
    Linking.getInitialURL().then(take);
    const s = Linking.addEventListener("url", e => { take(e.url); });
    return () => s.remove();
  }, []);
}
