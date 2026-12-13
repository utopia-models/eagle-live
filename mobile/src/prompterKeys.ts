// The laptop Prompter's pure rules, kept out of the component so they can be tested without a browser. The desktop app (app/src/main.rs) registers
// Up / Down / Left / Right / Tab as GLOBAL hotkeys while the window is on screen, so the page never receives those key events; the app calls
// window.eagleLiveStep(+-1), window.eagleLivePart(+-1) and window.eagleLiveTab() instead. A plain keydown (a browser, or the app without the hotkeys) means the same.

export type KeyAction = { kind: "line"; d: 1 | -1 } | { kind: "script"; d: 1 | -1 };

/** keydown -> what it does. Anything else (a typed letter, a modifier chord) is not ours. */
export function keyAction(key: string, mods: { ctrl?: boolean; alt?: boolean; meta?: boolean } = {}): KeyAction | null {
  if (mods.ctrl || mods.alt || mods.meta) return null;
  switch (key) {
    case "ArrowDown": return { kind: "line", d: 1 };
    case "ArrowUp": return { kind: "line", d: -1 };
    case "ArrowRight": return { kind: "script", d: 1 };
    case "ArrowLeft": return { kind: "script", d: -1 };
    default: return null;
  }
}

/** The line stays inside the script: moving past the first or last line stays put. */
export const clampLine = (cur: number, d: number, n: number) => (n <= 0 ? 0 : Math.max(0, Math.min(n - 1, cur + d)));

/** The body of POST /prompter/position (1-based line, the text on it): the cursor the take's row_times and Eagle follow. */
export function positionBody(title: string, lines: string[], cur: number) {
  const i = Math.min(Math.max(0, cur), Math.max(0, lines.length - 1));
  return { part: 1, parts: 1, title, line: i + 1, lines: lines.length, text: lines[i] || "" };
}

/** Send a position when it changed, or unchanged every 5 s so a restarted server learns it; never for an empty script. */
export function shouldSend(prevJson: string, nextJson: string, lastAt: number, now: number, nLines: number, force = false) {
  if (nLines <= 0) return false;
  return force || nextJson !== prevJson || now - lastAt >= 5000;
}
