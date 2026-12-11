// Up / Down / PageUp / PageDown scroll the screen in front (Prep, Session, Calendar). Tyler 12-11: "I can't even scroll up and down on the prep tab."
// Why it broke: the desktop app (app/src/main.rs, plain_keys) registers plain Up / Down as GLOBAL hotkeys while the window is on screen, so the page
// never gets those keydowns; main.rs calls window.vizierStep(+-1) instead, and only the Prompter defined it. Each screen that uses this hook pushes
// itself on a stack while mounted; the top one scrolls (Prep card -> Drill -> Back hands the keys back to the card). The Prompter keeps its own
// vizierStep: it is only bound while no scroll screen is mounted (one tab at a time). Plain keydown (a browser, the web build) does the same.
import { useEffect, useRef } from "react";
import { Platform } from "react-native";
import { scrollDelta, STEP } from "./arrowScrollKeys";

type Go = (dy: number) => void;
const stack: Go[] = [];
const top = () => stack[stack.length - 1];
const step = (d: number) => top()?.((d > 0 ? 1 : -1) * STEP);
const onKey = (e: KeyboardEvent) => {
  const tag = (e.target as HTMLElement)?.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || !top()) return;
  const dy = scrollDelta(e.key, { ctrl: e.ctrlKey, alt: e.altKey, meta: e.metaKey });
  if (!dy) return;
  top()!(dy); e.preventDefault();
};

/** Returns the props to spread on the screen's ScrollView: `<ScrollView {...useArrowScroll()} ...>`. */
export function useArrowScroll() {
  const ref = useRef<any>(null), y = useRef(0);
  useEffect(() => {
    if (Platform.OS !== "web" || typeof window === "undefined") return;
    const go: Go = dy => {
      const el: HTMLElement | undefined = ref.current?.getScrollableNode?.();
      if (el && typeof el.scrollBy === "function") { el.scrollBy({ top: dy, behavior: "smooth" }); return; }
      y.current = Math.max(0, y.current + dy); ref.current?.scrollTo?.({ y: y.current, animated: true });
    };
    const w = window as any;
    if (!stack.length) { window.addEventListener("keydown", onKey, true); }
    stack.push(go); w.vizierStep = step;
    return () => {
      const i = stack.lastIndexOf(go); if (i >= 0) stack.splice(i, 1);
      if (!stack.length) { window.removeEventListener("keydown", onKey, true); if (w.vizierStep === step) delete w.vizierStep; }
    };
  }, []);
  return { ref, onScroll: (e: any) => { y.current = e.nativeEvent.contentOffset.y; }, scrollEventThrottle: 50 };
}
