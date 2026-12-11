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
