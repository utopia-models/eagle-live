// On-device speech recognition (Android SpeechRecognizer with the offline pack): feeds voice-follow and the "start" / "stop" commands. Keeps itself running.
import { useEffect, useRef } from "react";
import { ExpoSpeechRecognitionModule, useSpeechRecognitionEvent } from "expo-speech-recognition";

export function useListen(on: boolean, onHeard: (text: string, final: boolean) => void, onStatus: (s: string) => void) {
  const live = useRef(false), cb = useRef(onHeard), st = useRef(onStatus), want = useRef(on), timer = useRef<any>(null);
  cb.current = onHeard; st.current = onStatus; want.current = on;

  const begin = async () => {
    if (!want.current || live.current) return;
    try {
      const p = await ExpoSpeechRecognitionModule.requestPermissionsAsync();
      if (!p.granted) { st.current("mic permission denied"); return; }
      const offline = ExpoSpeechRecognitionModule.supportsOnDeviceRecognition();
      live.current = true;
      ExpoSpeechRecognitionModule.start({ lang: "en-US", interimResults: true, continuous: true, requiresOnDeviceRecognition: offline, addsPunctuation: false,
        androidIntentOptions: { EXTRA_LANGUAGE_MODEL: "free_form" } });
      st.current(offline ? "listening (on this phone)" : "listening (online: no offline pack)");
    } catch (e: any) { live.current = false; st.current("mic: " + String(e?.message ?? e)); again(2500); }
  };
  const again = (ms: number) => { clearTimeout(timer.current); timer.current = setTimeout(begin, ms); };

  useSpeechRecognitionEvent("result", e => { const t = e.results?.[0]?.transcript; if (t) cb.current(t, !!e.isFinal); });
  useSpeechRecognitionEvent("end", () => { live.current = false; if (want.current) again(300); });
  useSpeechRecognitionEvent("error", e => { live.current = false; st.current("mic: " + (e.message || e.error)); if (want.current && e.error !== "not-allowed") again(1500); });

  useEffect(() => {
    if (on) begin();
    else { clearTimeout(timer.current); try { ExpoSpeechRecognitionModule.abort(); } catch {} live.current = false; st.current("mic off"); }
    return () => { clearTimeout(timer.current); };
  }, [on]);
}
