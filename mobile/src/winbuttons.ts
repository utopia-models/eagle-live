// The window buttons on the desktop pill, in a browser's order and look (UTO-13626, Tyler 11-29: "a simple way to have Osman exit out
// like a normal browser and minimize, he doesn't have keyboard shortcuts"): minimize, maximize/restore, close, right-most; close turns
// red under the mouse, and each says in words what it does. Pure data (no react-native), so the order and the words are unit-tested.
export type WinAction = "minimize" | "maximize" | "close";
export type WinButton = { action: WinAction; label: string; glyph: string; tip: string; danger?: boolean };
export const WIN_BUTTONS: readonly WinButton[] = [
  { action: "minimize", label: "Minimize", glyph: "–", tip: "Minimize · click Eagle Live on the taskbar to bring it back" },
  { action: "maximize", label: "Maximize", glyph: "□", tip: "Maximize / restore size" },
  { action: "close", label: "Close", glyph: "✕", tip: "Close Eagle Live", danger: true },
];
/** The fill under the mouse: a browser's light grey for minimize/maximize, its red for close. */
export const hoverFill = (b: WinButton, hovered: boolean) => (hovered ? (b.danger ? "#e81123" : "rgba(255,255,255,0.18)") : "transparent");
