// Device pairing. A pairing link may carry the server URL (server= / s=) and the Start-listening token (pair= / t=):
// vizier://pair?server=<url>&t=<token> on the phone, /app/?pair=<token> on the web build (which is always same-origin).
// The token is stored once (app-private storage: localStorage on the web, the app's own SQLite on the phone) and sent as X-Vizier-Listen.
// The server can also be typed on the Settings screen (UTO-12644: no server is built in).
import { useEffect } from "react";
import { Linking, Platform } from "react-native";
import { getKv, setKv } from "./db";
import { setServer } from "./api";
import { parsePairLink } from "./server";

export const pairedToken = () => getKv<string>("listen_token", "");
const take = async (url?: string | null) => {
  const p = parsePairLink(url);
  if (p.server && Platform.OS !== "web") await setServer(p.server);
  if (p.token) await setKv("listen_token", p.token);
  return !!(p.token || p.server);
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
