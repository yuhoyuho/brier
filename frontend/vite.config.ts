import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The API runs separately; /api is proxied so the browser sees one origin (as behind Caddy).
const apiOrigin = process.env.BRIER_API_ORIGIN ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": { target: apiOrigin, changeOrigin: false },
    },
  },
  test: {
    // Playwright owns e2e/*.spec.ts; Vitest runs only unit tests under src/.
    include: ["src/**/*.test.{ts,tsx}"],
    environment: "node",
  },
});
