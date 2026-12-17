import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// En desarrollo, /api va al gateway nginx local (mismo origen que en producción).
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: { "/api": "http://127.0.0.1:8080" },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    restoreMocks: true,
  },
});
