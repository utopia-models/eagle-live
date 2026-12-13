// The Calendar tab's pure helpers (UTO-16472), kept out of the screen so node tests can load them.
export const who = (a?: string[]) => (a && a.length ? a.slice(0, 3).join(", ") + (a.length > 3 ? ` +${a.length - 3}` : "") : "");
// "in 4 min" / "in 2 h" / "now" for a meeting that has not ended; "" past a day out or once it ended.
export const until = (start: string, end: string, now = Date.now()) => {
  const s = Date.parse(start), e = Date.parse(end);
  if (!(e > now)) return "";
  if (s <= now) return "now";
  const m = Math.ceil((s - now) / 60000);
  return m < 60 ? `in ${m} min` : m < 24 * 60 ? `in ${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}` : "";
};
