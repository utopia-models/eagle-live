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
