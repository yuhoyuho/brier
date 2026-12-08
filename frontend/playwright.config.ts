import { defineConfig, devices } from "@playwright/test";

const apiPort = process.env.BRIER_VERIFY_API_PORT ?? "8765";
const webPort = process.env.BRIER_VERIFY_WEB_PORT ?? "4173";
const apiOrigin = `http://127.0.0.1:${apiPort}`;
const baseURL = `http://127.0.0.1:${webPort}`;
const logDir = process.env.BRIER_VERIFY_LOG_DIR;

export default defineConfig({
  testDir: "./e2e",
  use: {
    baseURL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  outputDir: logDir ? `${logDir}/playwright-results` : "test-results",
  reporter: [
    ["list"],
    ["html", { open: "never", outputFolder: logDir ? `${logDir}/playwright-report` : "playwright-report" }],
  ],
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: `uv run --project ../backend --no-sync uvicorn brier.api.main:app --host 127.0.0.1 --port ${apiPort}`,
      url: `${apiOrigin}/api/v1/healthz`,
      reuseExistingServer: false,
      stdout: "pipe",
      stderr: "pipe",
    },
    {
      command: `npm run dev -- --host 127.0.0.1 --port ${webPort} --strictPort`,
      url: baseURL,
      env: { BRIER_API_ORIGIN: apiOrigin, VITE_BRIER_E2E: "1" },
      reuseExistingServer: false,
      stdout: "pipe",
      stderr: "pipe",
    },
  ],
});
