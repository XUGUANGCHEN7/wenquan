import { defineConfig } from "vite"
import uniModule from "@dcloudio/vite-plugin-uni"

const uni = uniModule.default || uniModule

export default defineConfig({
  plugins: [uni(), {
    name: "dining-cart-vendor-chunk",
    outputOptions(options) {
      const original = options.manualChunks
      return {
        ...options,
        manualChunks(id, api) {
          // The cart is shared by all three ordering pages. Load it with the
          // already-registered Vue runtime rather than a separate utils chunk.
          if (id.replace(/\\/g, "/").endsWith("/src/utils/dining-cart-state.js")) return "common/vendor"
          if (typeof original === "function") return original(id, api)
          if (original && typeof original === "object") {
            for (const [name, modules] of Object.entries(original)) if (modules.includes(id)) return name
          }
        },
      }
    },
  }],
})
