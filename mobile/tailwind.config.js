// Tokens: shadcn/React Native Reusables variable names, values = Radix Colors dark scales (sand, amber, red, green; MIT, @radix-ui/colors, read from the package).
/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./index.ts", "./src/**/*.{ts,tsx}"],
  presets: [require("nativewind/preset")],
  theme: {
    extend: {
      colors: {
        background: "#111110",           // sand-1
        foreground: "#eeeeec",           // sand-12
        card: "#222221",                 // sand-3
        muted: { DEFAULT: "#2a2a28", foreground: "#b5b3ad" },   // sand-4, sand-11
        border: "#3b3a37",               // sand-6
        faint: "#6f6d66",                // sand-9
        primary: { DEFAULT: "#ffc53d", foreground: "#111110" }, // amber-9: the one accent
        destructive: "#e5484d",          // red-9: record
        success: "#30a46c",              // green-9: ring/tint only
      },
    },
  },
};
