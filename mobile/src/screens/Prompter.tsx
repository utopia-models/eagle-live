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
    return () => { if (w.eagleLiveStep) delete w.eagleLiveStep; };
  }, []);
  return (
    <View style={{ flex: 1 }}>
      {/* react-native-web renders this DOM element */}
      {(<iframe title="Prompter" src={UNIVERSE_URL + "/prompter"} style={{ border: 0, width: "100%", height: "100%", background: "#111113" }} />) as any}
    </View>
  );
}
