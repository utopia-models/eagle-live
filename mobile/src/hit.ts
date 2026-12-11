// Pure hit-rect helpers (no react-native import, so node tests load them).
export const SEL = '[data-hit],[role="button"],[role="tab"],[role="link"],[role="switch"],button,a,input,textarea,select,[tabindex="0"]';
/** Spread on a ScrollView (react-native-web turns dataSet into data-hit="1"): on the desktop's click-through window the whole
 *  scroll area takes the mouse, so the wheel scrolls it. Without it only buttons and links were hit rects, and a wheel over a
 *  page's text or padding went through the window to the app underneath: "I can't scroll on the prep page" (UTO-13693). */
export const SCROLL_HIT = { dataSet: { hit: "1" } } as const;
export type Rect = { x: number; y: number; w: number; h: number };

/** The bounding boxes (CSS px, window client area) of everything clickable; tiny or hidden ones are dropped. Pure over a list of elements, so it is unit-tested. */
export function rectsOf(els: { getBoundingClientRect(): { left: number; top: number; width: number; height: number } }[]): Rect[] {
  const out: Rect[] = [];
  for (const e of els) { const r = e.getBoundingClientRect(); if (r.width >= 4 && r.height >= 4) out.push({ x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height) }); }
  return out;
}
export const sameRects = (a: Rect[], b: Rect[]) => a.length === b.length && a.every((r, i) => r.x === b[i].x && r.y === b[i].y && r.w === b[i].w && r.h === b[i].h);

