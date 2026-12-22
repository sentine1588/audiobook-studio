import { defineConfig } from "vite"
import react from "@vitejs/plugin-react"

export default defineConfig({
  plugins: [
    react(),
    {
      // Studio must work offline. S2's default Fonts component preloads Typekit
      // assets, including a remote script for some locales. Use bundled Inter.
      name: "studio-local-fonts",
      enforce: "pre",
      resolveId(id, importer) {
        if (id === "./Fonts.mjs" && importer?.endsWith("/@react-spectrum/s2/dist/private/Provider.mjs")) {
          return "\0studio-local-fonts"
        }
      },
      load(id) {
        if (id === "\0studio-local-fonts") return "export const Fonts = () => null"
      },
    },
  ],
  optimizeDeps: { exclude: ["@react-spectrum/s2"] },
  base: "/studio/",
  build: { rollupOptions: { input: ["index.html", "editor.html"] } },
  server: {
    host: "127.0.0.1",
    proxy: { "^/(api/|media/|web/|\\?|$)": "http://127.0.0.1:8765" },
  },
})
