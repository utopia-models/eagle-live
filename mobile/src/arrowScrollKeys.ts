// Pure key rules of arrowScroll.ts (no react-native import, so node tests load them).
export const STEP = 120;

/** keydown -> pixels to scroll (0 = not ours). A modifier chord is never ours (Alt+Up/Down drive the Prompter, Ctrl+Alt+arrows move the window). */
export function scrollDelta(key: string, mods: { ctrl?: boolean; alt?: boolean; meta?: boolean } = {}): number {
  if (mods.ctrl || mods.alt || mods.meta) return 0;
  switch (key) {
    case "ArrowDown": return STEP;
    case "ArrowUp": return -STEP;
    case "PageDown": return STEP * 5;
    case "PageUp": return -STEP * 5;
    default: return 0;
  }
}

/** Row lists (the Session log): Up / Down move the selected row, Enter opens or closes its detail, Escape closes it. A chord is never ours. */
export type RowAction = { kind: "move"; d: 1 | -1 } | { kind: "open" } | { kind: "close" };
export function rowAction(key: string, mods: { ctrl?: boolean; alt?: boolean; meta?: boolean } = {}): RowAction | null {
  if (mods.ctrl || mods.alt || mods.meta) return null;
  switch (key) {
    case "ArrowDown": return { kind: "move", d: 1 };
    case "ArrowUp": return { kind: "move", d: -1 };
    case "Enter": return { kind: "open" };
    case "Escape": return { kind: "close" };
    default: return null;
  }
}

/** The selected row stays inside the list: past either end stays put. -1 (none yet) + Down lands on row 0. */
export const clampRow = (cur: number, d: number, n: number) => (n <= 0 ? -1 : Math.max(0, Math.min(n - 1, cur + d)));

/** The Session log's Up / Down (ask 10469, Tyler 12-11: "I'm not able to scroll up and down"): the row to select next, or null = scroll the page.
 *  Nothing selected (-1), Up past the first row or Down past the last one, or an empty list: the key scrolls the page, so the session card,
 *  the status strip and the run-of-show above the log stay reachable. A clicked row is the only way into row mode. */
export const rowStep = (cur: number, d: number, n: number): number | null => {
  if (cur < 0 || n <= 0) return null;
  const i = cur + d;
  return i < 0 || i >= n ? null : i;
};
