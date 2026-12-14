// One way for a screen to bring another tab to the front (the Calendar's Join opens the Calls tab once listening starts). App.tsx owns the tab state and
// registers its setter here; a screen calls goTab(id). No setter (a test, a screen rendered alone) means a no-op.
let go: ((id: string) => void) | null = null;
export const setTabSetter = (f: ((id: string) => void) | null) => { go = f; };
export const goTab = (id: string) => { go?.(id); };
/** The tab the window opens on: `?tab=<id>` (the laptop loader passes its query through to /app/, so `eagle-live.exe --ui=...?tab=session` or a
 *  CDP navigate can open the Session tab without a click: Tyler 12-14, UTO-19224), else the Calendar (home). Unknown ids fall back to home. */
export const initialTab = (search: string, ids: readonly string[], home = "calendar"): string => {
  const m = /[?&]tab=([^&#]*)/.exec(search || "");
  const want = m ? decodeURIComponent(m[1]).toLowerCase() : "";
  return ids.includes(want) ? want : home;
};
