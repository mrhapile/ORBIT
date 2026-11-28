import { defineConfig } from "@playwright/test";

const existing = process.env.PLAYWRIGHT_EXISTING_URL;
const realCredentials = Boolean(process.env.CONTINUUM_E2E_CREDENTIALS);
const baseURL = existing || "http://127.0.0.1:8765";

export default defineConfig({
  testDir: "./tests/e2e",
  fullyParallel: false,
  workers: 1,
  timeout: 30_000,
  expect: { timeout: 8_000 },
  reporter: "list",
  use: {
    baseURL,
    viewport: { width: 1440, height: 980 },
    channel: process.env.PLAYWRIGHT_CHANNEL || undefined,
    trace: realCredentials ? "off" : "retain-on-failure",
    screenshot: realCredentials ? "off" : "only-on-failure",
  },
  ...(existing
    ? {}
    : {
        webServer: {
          command: "npm run build && .venv/bin/python -m tests.e2e.server",
          url: baseURL + "/api/v1/live",
          timeout: 60_000,
          reuseExistingServer: false,
        },
      }),
});
