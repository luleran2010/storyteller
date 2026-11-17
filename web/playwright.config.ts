import { defineConfig } from '@playwright/test'

// End-to-end tests run against the mock API (plan 9), so they need no backend and no model.
// They use the installed Microsoft Edge (channel msedge) instead of a downloaded browser; set PW_CHANNEL to override.
export default defineConfig({
  testDir: 'e2e',
  timeout: 30_000,
  fullyParallel: false,
  workers: 1,
  use: {
    baseURL: 'http://localhost:5174',
    channel: process.env.PW_CHANNEL ?? 'msedge',
    viewport: { width: 1440, height: 900 },
    trace: 'retain-on-failure',
  },
  webServer: {
    command: 'npm run dev:mock',
    url: 'http://localhost:5174',
    reuseExistingServer: true,
    env: { MOCK_DELAY: '2' },
    timeout: 60_000,
  },
})
