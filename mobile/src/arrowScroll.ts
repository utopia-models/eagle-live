// Up / Down / PageUp / PageDown scroll the screen in front (Prep, Session, Calendar). Tyler 12-11: "I can't even scroll up and down on the prep tab."
// Why it broke: the desktop app (app/src/main.rs, plain_keys) registers plain Up / Down as GLOBAL hotkeys while the window is on screen, so the page
// never gets those keydowns; main.rs calls window.eagleLiveStep(+-1) instead, and only the Prompter defined it. Each screen that uses this hook pushes
// itself on a stack while mounted; the top one scrolls (Prep card -> Drill -> Back hands the keys back to the card). The Prompter keeps its own
// eagleLiveStep: it is only bound while no scroll screen is mounted (one tab at a time). Plain keydown (a browser, the web build) does the same.
import { useEffect, useRef } from "react";
import { Platform } from "react-native";
import { rowAction, scrollDelta, STEP } from "./arrowScrollKeys";

type Go = (dy: number) => void;
/** A screen with rows (Session): once a row is selected Up / Down move it instead of scrolling; Enter opens it, Escape closes it. PageUp / PageDown always scroll. */
/** move() returns false when the key is not a row move (no row selected, past either end): the page scrolls instead (ask 10469). */
export type Rows = { move(d: 1 | -1): boolean | void; open(): void; close(): void };
type Ent = { go: Go; rows: { current?: Rows } };
const stack: Ent[] = [];
const top = () => stack[stack.length - 1];
const step = (d: number) => { const t = top(), r = t?.rows.current; if (r && r.move(d > 0 ? 1 : -1) !== false) return; t?.go((d > 0 ? 1 : -1) * STEP); };
const onKey = (e: KeyboardEvent) => {
  const tag = (e.target as HTMLElement)?.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || !top()) return;
  const mods = { ctrl: e.ctrlKey, alt: e.altKey, meta: e.metaKey }, r = top().rows.current;
  const ra = r && rowAction(e.key, mods);
  if (r && ra) {
    // a focused button keeps its own Enter (a click); the row list takes Enter only from the page
    if (ra.kind === "open" && (tag === "BUTTON" || tag === "A")) return;
    if (ra.kind === "move") { if (r.move(ra.d) === false) { top().go(ra.d * STEP); e.preventDefault(); return; } }   // not a row move: scroll the page
    else if (ra.kind === "open") r.open(); else r.close();
    e.preventDefault(); e.stopPropagation(); return;   // not also the focused row's own press
  }
  const dy = scrollDelta(e.key, mods);
  if (!dy) return;
  top().go(dy); e.preventDefault();
};

/** Returns the props to spread on the screen's ScrollView: `<ScrollView {...useArrowScroll()} ...>`. Pass `rows` for a list with a selected row. */
export function useArrowScroll(rows?: Rows) {
  const ref = useRef<any>(null), y = useRef(0), rr = useRef<Rows | undefined>(rows);
  rr.current = rows;
  useEffect(() => {
    if (Platform.OS !== "web" || typeof window === "undefined") return;
    const go: Go = dy => {
      const el: HTMLElement | undefined = ref.current?.getScrollableNode?.();
      if (el && typeof el.scrollBy === "function") { el.scrollBy({ top: dy, behavior: "smooth" }); return; }
      y.current = Math.max(0, y.current + dy); ref.current?.scrollTo?.({ y: y.current, animated: true });
    };
    const w = window as any;
    if (!stack.length) { window.addEventListener("keydown", onKey, true); }
    const ent: Ent = { go, rows: rr };
    stack.push(ent); w.eagleLiveStep = step;
    return () => {
      const i = stack.lastIndexOf(ent); if (i >= 0) stack.splice(i, 1);
      if (!stack.length) { window.removeEventListener("keydown", onKey, true); if (w.eagleLiveStep === step) delete w.eagleLiveStep; }
    };
  }, []);
  return { ref, onScroll: (e: any) => { y.current = e.nativeEvent.contentOffset.y; }, scrollEventThrottle: 50 };
}
