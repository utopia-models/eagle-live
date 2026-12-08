import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "node:path";

// FLAT output (the server serves /ui/<file> one level only): fixed names, no code splitting, no service worker.
export default defineConfig({
  base: "./",
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(__dirname, "src") } },
  build: {
    outDir: "dist",
    emptyOutDir: true,   // dist is scratch; app/ui is never an outDir
    assetsDir: "",
    cssCodeSplit: false,
    modulePreload: false,
    sourcemap: false,
    rollupOptions: {
      input: path.resolve(__dirname, "app2.html"),
      output: { entryFileNames: "app2.js", chunkFileNames: "app2-[name].js", assetFileNames: "app2.[ext]", inlineDynamicImports: true },
    },
  },
  test: { environment: "jsdom", include: ["test/**/*.test.tsx"] },
});
