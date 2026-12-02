import { defineConfig } from '@playwright/test'

const apiBase = process.env.E2E_API_BASE_URL ?? 'http://127.0.0.1:8001'
const webBase = process.env.E2E_WEB_BASE_URL ?? 'http://127.0.0.1:5174'

export default defineConfig({
  testDir: './e2e',
  timeout: 90_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: webBase,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  metadata: {
    apiBase,
    webBase,
  },
})
