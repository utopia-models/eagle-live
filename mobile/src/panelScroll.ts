// Up / Down / PageUp / PageDown scroll whatever tab is in front: ONE rule in the shell, not a key handler per screen (UTO-14084,
// Tyler 12-11: "I can't even scroll up and down on the prep tab ... don't brute force this").
//
// Why a shell rule: the desktop app (app/src/main.rs plain_keys) registers the plain arrows as GLOBAL hotkeys while the window is on
// screen, so the page never receives those keydowns; it calls window.vizierStep(+-1) instead. Only the laptop Prompter defined
// vizierStep, so on Prep, Calendar, Calls, Session and Settings the arrows did nothing (Session's own keydown handler, #114, never fired
// on the desktop either). The shell owns a FALLBACK vizierStep that scrolls the front panel; a screen that binds the arrows itself
// (useArrowScroll in arrowScroll.ts on Prep / Calendar / Session / Calls, UTO-14086; the Prompter steps lines) sets its own, and the
// shell leaves that one alone. In a plain browser the same rule runs on keydown, after the screen's handler and only if it did not take the key.
// Pure (no react-native import), so node tests cover it.

export const STEP = 72;   // px per arrow press; a page key moves 5 steps

/** keydown -> pixels to scroll (0: not ours). Modifier chords and typing in a field are never ours. */
export function keyDelta(key: string, mods: { ctrl?: boolean; alt?: boolean; meta?: boolean } = {}, typing = false): number {
  if (typing || mods.ctrl || mods.alt || mods.meta) return 0;
  switch (key) {
    case "ArrowDown": return STEP;
    case "ArrowUp": return -STEP;
    case "PageDown": return STEP * 5;
    case "PageUp": return -STEP * 5;
    default: return 0;
  }
}

/** The new scrollTop: inside [0, scrollHeight - clientHeight]. */
export const clampScroll = (top: number, dy: number, scrollHeight: number, clientHeight: number) =>
  Math.max(0, Math.min(Math.max(0, scrollHeight - clientHeight), top + dy));

export type Box = { scrollTop: number; scrollHeight: number; clientHeight: number; clientWidth: number; overflowY: string };

/** The panel's scroller: the widest element whose content overflows and that scrolls (overflow-y auto/scroll); the first one wins a tie. -1 when none. */
export function pickScroller(boxes: Box[]): number {
  let best = -1, w = -1;
  boxes.forEach((b, i) => {
    if (!/^(auto|scroll)$/.test(b.overflowY) || b.scrollHeight - b.clientHeight < 2 || b.clientHeight < 20) return;
    if (b.clientWidth > w) { best = i; w = b.clientWidth; }
  });
  return best;
}

/** Scroll the front panel (the element with id `rootId` and everything under it) by dy px. True when something scrolled. */
export function scrollPanel(dy: number, rootId = "panel", doc: Document | undefined = typeof document === "undefined" ? undefined : document): boolean {
  const root = doc?.getElementById(rootId); if (!root || !dy) return false;
  const els = [root, ...Array.from(root.querySelectorAll<HTMLElement>("*"))];
  const view = doc!.defaultView!;
  const boxes = els.map(e => ({ scrollTop: e.scrollTop, scrollHeight: e.scrollHeight, clientHeight: e.clientHeight, clientWidth: e.clientWidth, overflowY: view.getComputedStyle(e).overflowY }));
  const i = pickScroller(boxes); if (i < 0) return false;
  const el = els[i], to = clampScroll(el.scrollTop, dy, el.scrollHeight, el.clientHeight);
  if (to === el.scrollTop) return false;
  // react-native-web puts its own scrollTo({x, y, animated}) on a ScrollView's node, which ignores the DOM's {top}: call the DOM's own.
  const dom = (view as any).Element?.prototype?.scrollTo as ((o: ScrollToOptions) => void) | undefined;
  if (dom) dom.call(el, { top: to, behavior: "smooth" }); else el.scrollTop = to;
  return true;
}

type Win = { vizierStep?: ((d: number) => void) & { shell?: boolean } };
/** Give the window the shell's vizierStep unless a screen set its own. Returns the undo (removes it only if it is still the shell's). */
export function installStep(w: Win, scroll: (dy: number) => unknown = scrollPanel): () => void {
  if (w.vizierStep && !w.vizierStep.shell) return () => {};
  const f = Object.assign((d: number) => { scroll(d > 0 ? STEP : -STEP); }, { shell: true });
  w.vizierStep = f;
  return () => { if (w.vizierStep === f) delete w.vizierStep; };
}
