// The Prompter tab: Universe owns the prompter (card 4e9a1af6, 2026-12-20: "One prompter built in Universe. The phone uses it natively; the laptop shows it in
// Eagle Live's window, which stays hidden from capture."). This tab only frames Universe's /prompter page; the scripts, the lines and the current line live there.
// Up / Down (the desktop's global hotkeys call window.eagleLiveStep) step Universe's prompter: POST /api/universe/prompter {cmd: next|prev}.
import { useEffect } from "react";
import { View } from "react-native";

export const UNIVERSE_URL = "https://universe.utopiamodels.ai";

const step = (d: number) => fetch(UNIVERSE_URL + "/api/universe/prompter", {
  method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ cmd: d > 0 ? "next" : "prev" }),
}).catch(() => {});

export default function Prompter() {
  useEffect(() => {
    const w = window as any;
    w.eagleLiveStep = (d: number) => { step(d); };
    // "Open Prompter" on a Universe web page (card 6cf85f87) bumps open_seq; this window comes forward (it is the capture-hidden one, so it never shows in a recording).
    let seen = -1;
    const poll = () => fetch(UNIVERSE_URL + "/api/universe/prompter", { cache: "no-store" }).then(r => r.json()).then(v => {
      const n = Number(v?.open_seq ?? 0);
      if (seen >= 0 && n > seen) { const win = w.__TAURI__?.window?.getCurrentWindow?.(); win?.show?.(); win?.setFocus?.(); }
      seen = n;
    }).catch(() => {});
    poll(); const t = setInterval(poll, 1000);
    return () => { clearInterval(t); if (w.eagleLiveStep) delete w.eagleLiveStep; };
  }, []);
  return (
    <View style={{ flex: 1 }}>
      {/* react-native-web renders this DOM element */}
      {(<iframe title="Prompter" src={UNIVERSE_URL + "/prompter"} style={{ border: 0, width: "100%", height: "100%", background: "#111113" }} />) as any}
    </View>
  );
}
