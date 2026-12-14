// Cluely's glass shapes, as RN style objects (web: CSS gradients and shadows; the phone ignores what it cannot draw). Colours come from theme.json (Clear sky: Radix slate + cyan).
import theme from "../theme.json";
const SH = "0 85px 34px #00000005, 0 48px 29px #00000014, 0 21px 21px #00000021, 0 5px 12px #00000029";
const w = (s: object) => s as any;
/** The pill and the card: the glass fill, a 1 px ring and Cluely's 5-layer shadow. */
export const glass = w({ backgroundColor: theme.background, boxShadow: `0 0 0 1px ${theme.ring}, 0 -0.5px 0 0 rgba(255,255,255,.8), ${SH}`, backdropFilter: "blur(24px) saturate(1.4)" });
/** The accent capsule (Ask, Start, Used on the current card): dark ink (primaryForeground) on cyan-10 -> cyan-9, never white. */
export const blueFill = w({ backgroundImage: `linear-gradient(${theme.blueTop}, ${theme.blueBottom})`, backgroundColor: theme.blueBottom, boxShadow: `0 0 0 .5px #11809c, ${SH}, inset 0 -1px ${theme.blueBottom}, inset 0 .5px #4ccce6` });
/** The grey round / chip button: slate-5 -> slate-4. */
export const greyFill = w({ backgroundImage: `linear-gradient(${theme.greyTop}, ${theme.greyBottom})`, backgroundColor: theme.greyBottom, boxShadow: `${SH}, inset 0 -1px #111113, inset 0 .5px #b0b4ba` });
/** Older suggestions and transcript lines fade: age 0 is full, each step older drops the opacity (floor 0.2). */
export const fadeOf = (age: number, steps: number) => Math.max(0.2, 1 - (Math.min(age, steps) / steps) * 0.8);
/** The desktop window's clear glass: the same ring and shadow, with an almost solid fill: the window has no blur-behind or backdrop rectangle any more (Tyler 12-14), so the pill and the card are the only things drawn. */
export const clearGlass = w({ backgroundColor: "rgba(17,17,19,0.94)", boxShadow: `0 0 0 1px ${theme.ring}, inset 0 1px 0 rgba(255,255,255,.14)`, backdropFilter: "blur(24px) saturate(1.4)" });   // no drop shadow: on a transparent window it draws a dark rectangle around the card
