import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  timeout: 120_000,
  expect: {
    timeout: 12_000,
  },
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : [["list"]],
  globalTeardown: "./e2e/global-teardown.ts",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://127.0.0.1:5173",
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command: "node ./e2e/e2e-backend.mjs",
      url: "http://127.0.0.1:8001/healthz",
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: "npm run dev -- --host 127.0.0.1 --port 5173 --strictPort",
      url: "http://127.0.0.1:5173",
      reuseExistingServer: false,
      timeout: 60_000,
      env: {
        ...process.env,
        VITE_API_BASE_URL: process.env.E2E_API_BASE_URL ?? "http://127.0.0.1:8001",
        VITE_FIREBASE_USE_EMULATOR: "true",
        VITE_FIREBASE_API_KEY: "demo-api-key",
        VITE_FIREBASE_AUTH_DOMAIN: "deadlinex-local.firebaseapp.com",
        VITE_FIREBASE_PROJECT_ID: "deadlinex-local",
        VITE_FIREBASE_AUTH_EMULATOR_URL: "http://127.0.0.1:9099",
      },
    },
  ],
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
});
