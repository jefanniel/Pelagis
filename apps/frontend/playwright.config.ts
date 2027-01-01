import { defineConfig } from '@playwright/test'

// Browser tests against a running stack: the API with PELAGIS_AGENT_DEMO_MODE=1
// and the built frontend. No model is called; see e2e/agent-queue.spec.ts.
export default defineConfig({
  testDir: 'e2e',
  timeout: 60_000,
  fullyParallel: false,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? 'http://127.0.0.1:3010',
    // The installed Chrome: no browser download needed.
    channel: 'chrome',
    viewport: { width: 390, height: 844 },
  },
})
