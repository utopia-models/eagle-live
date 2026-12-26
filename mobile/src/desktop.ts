// The desktop (Tauri) bridge of the one app: reports what is clickable so the shell can be click-through everywhere else (Cluely's overlay lets clicks reach the app
// underneath), and carries the pill menu's actions. Inert on the phone and in a plain browser.
import { useEffect, useState } from "react";
import { Platform } from "react-native";

import { SEL, rectsOf, sameRects, type Rect } from "./hit";
import theme from "./theme.json";
const tauri = (): any => (Platform.OS === "web" && typeof window !== "undefined" ? (window as any).__TAURI__?.core : undefined);
export const isDesktop = () => !!tauri();

/** Desktop only: send the clickable rects whenever the layout changes (observer + resize, one frame apart, only when they differ). */
export function useHitRects() {
  useEffect(() => {
    const t = tauri(); if (!t) return;
    let last: Rect[] = [], raf = 0;
    const send = () => { raf = 0; const rs = rectsOf(Array.from(document.querySelectorAll(SEL))); if (!sameRects(rs, last)) { last = rs; t.invoke("hit_rects", { rects: rs }).catch(() => {}); } };
    const kick = () => { if (!raf) raf = requestAnimationFrame(send); };
    const mo = new MutationObserver(kick); mo.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["style", "class"] });
    window.addEventListener("resize", kick); document.addEventListener("scroll", kick, true);
    const iv = setInterval(kick, 1000); kick();
    return () => { mo.disconnect(); window.removeEventListener("resize", kick); document.removeEventListener("scroll", kick, true); clearInterval(iv); if (raf) cancelAnimationFrame(raf); };
  }, []);
}

/** Interact mode (Alt+C): the shell calls window.eagleLiveInteract(bool) when it changes; the pill shows it. */
export function useInteract() {
  const [on, setOn] = useState<boolean | null>(null);   // null until the shell reports (an older exe never does)
  useEffect(() => { if (Platform.OS !== "web") return; const w = window as any; w.eagleLiveInteract = (v: boolean) => setOn(!!v); return () => { delete w.eagleLiveInteract; }; }, []);
  return on;
}
export const winCtl = (action: "close" | "interact" | "quit" | "minimize" | "maximize" | "hide") => tauri()?.invoke("win_ctl", { action }).catch(() => {});
export type Edge = "n" | "s" | "e" | "w" | "ne" | "nw" | "se" | "sw";
/** Drag the window by the pill: the native move loop (win_ctl "drag"). */
export const startDrag = () => { tauri()?.invoke("win_ctl", { action: "drag" }).catch(() => {}); };
/** Resize from an edge or corner: the native resize loop (win_ctl "resize:<edge>"); main.rs remembers the size (window.json). */
export const startResize = (e: Edge) => { tauri()?.invoke("win_ctl", { action: "resize:" + e }).catch(() => {}); };
/** Thin, inset, never-clipped scrollbar (Cluely style): a 6 px pill 4 px in from the card's right edge, track pulled 12 px off the top and bottom so
 *  the card's 22 px rounded corners never cut it, no arrow buttons (the old Windows scrollbar's triangles were clipped at the corner). */
export const SCROLLBAR_CSS = "::-webkit-scrollbar{width:14px;height:14px}::-webkit-scrollbar-track{background:transparent;margin:12px 0}"
  + `::-webkit-scrollbar-thumb{background:${theme.border};border-radius:999px;border:4px solid transparent;border-left-width:4px;background-clip:content-box;min-height:40px}`
  + `::-webkit-scrollbar-thumb:hover{background:${theme.ring};background-clip:content-box}::-webkit-scrollbar-button,::-webkit-scrollbar-corner{display:none;width:0;height:0}`;
/** Web and desktop: the scrollbar style. Desktop only: the page itself is transparent and the window has no backdrop (tauri.conf has no windowEffects),
 *  so only the pill and the card are drawn: no background rectangle behind them. */
export function useClearWindow() {
  useEffect(() => {
    if (Platform.OS !== "web" || typeof document === "undefined") return;
    const st = document.createElement("style");
    st.textContent = SCROLLBAR_CSS + (tauri() ? "html,body,#root{background:transparent!important}" : "");
    document.head.appendChild(st);
    return () => { st.remove(); };
  }, []);
}
