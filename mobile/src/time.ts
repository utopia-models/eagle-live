// Every time Eagle Live shows is Cairo time (Africa/Cairo, Tyler's zone), whatever zone the phone, laptop or server is in
// (Tyler's Eagle Eye audit 12-20, fleet#17412: the app showed UTC). One set of formatters; never a raw ISO or UTC string on screen.
export const TZ = "Africa/Cairo";
const cache = new Map<string, Intl.DateTimeFormat>();
const fmt = (o: Intl.DateTimeFormatOptions) => {
  const k = JSON.stringify(o);
  let f = cache.get(k);
  if (!f) { f = new Intl.DateTimeFormat("en-GB", { ...o, timeZone: TZ }); cache.set(k, f); }
  return f;
};
const asDate = (t: Date | number | string) => (t instanceof Date ? t : typeof t === "number" ? new Date(t * 1000) : new Date(t));
const HM: Intl.DateTimeFormatOptions = { hour: "2-digit", minute: "2-digit", hourCycle: "h23" };
/** 18:00 (epoch seconds, a Date or an ISO string). */
export const cairoClock = (t: Date | number | string) => fmt(HM).format(asDate(t));
/** Sat 18:00 with weekday, else 18:00 (Tyler 12-19: Saturday 18:00, never 06:00 PM). */
export const cairo24 = (d: Date | number | string, weekday = false) => fmt(weekday ? { weekday: "short", ...HM } : HM).format(asDate(d));
/** Sat 19 Dec, 18:00. */
export const cairoWhen = (t: Date | number | string) => fmt({ weekday: "short", day: "numeric", month: "short", ...HM }).format(asDate(t));
/** The Cairo calendar day as YYYY-MM-DD. */
export const cairoDay = (t: Date | number | string = new Date()) => {
  const p = Object.fromEntries(fmt({ year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(asDate(t)).map(x => [x.type, x.value]));
  return `${p.year}-${p.month}-${p.day}`;
};
