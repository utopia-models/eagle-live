// One way for a screen to bring another tab to the front (the Calendar's Join opens the Calls tab once listening starts). App.tsx owns the tab state and
// registers its setter here; a screen calls goTab(id). No setter (a test, a screen rendered alone) means a no-op.
let go: ((id: string) => void) | null = null;
export const setTabSetter = (f: ((id: string) => void) | null) => { go = f; };
export const goTab = (id: string) => { go?.(id); };
