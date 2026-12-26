// Tokens: shadcn/React Native Reusables variable names; the values live in src/theme.json (the Eagle family dark look, fleet#19106).
const T = require("./src/theme.json");
/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./index.ts", "./src/**/*.{ts,tsx}"],
  presets: [require("nativewind/preset")],
  theme: {
    extend: {
      colors: {
        background: T.background,
        foreground: T.foreground,
        card: T.card,                    // glass: translucent white over the dark background
        muted: { DEFAULT: T.muted, foreground: T.mutedForeground },
        border: T.border,
        panel: T.panel,
        ring: T.ring,
        faint: T.faint,
        primary: { DEFAULT: T.primary, foreground: T.primaryForeground },   // the one accent: the family accent (theme.json), primaryForeground ink on it
        destructive: T.destructive,      // record / not listening
        success: T.success,              // listening: ring/tint only
      },
    },
  },
};
