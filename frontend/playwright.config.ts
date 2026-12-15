import { defineConfig, devices } from '@playwright/test';

import {
  APP_URL,
  BRING_E2E_PORT,
  DEMO_E2E_PORT,
  E2E_PORT,
  FIXTURE_PAGES_DIR,
  FIXTURE_PORT,
  FIXTURE_URL,
  WEEK_E2E_PORT,
} from './e2e/support/env';

/**
 * Playwright E2E (PIANO.md §6, T03). Run with `make e2e`.
 *
 * - Chromium only, two projects: "mobile" (Pixel 7: Android Chrome user agent, touch,
 *   at 390×844, the reference phone of PIANO.md §0 D7) and "desktop" (1440×900).
 * - A dedicated server (`scripts/e2e_server.py`): SPA build + backend on MESTOLO_E2E_PORT,
 *   with a data folder recreated at every run.
 * - The same server also runs a second backend on MESTOLO_E2E_BRING_PORT (default
 *   MESTOLO_E2E_PORT + 2) with the fake Bring! account (T43, `e2e/bring.spec.ts`), and a
 *   third one on MESTOLO_E2E_DEMO_PORT (default MESTOLO_E2E_PORT + 3) with an empty
 *   recipe book for the demo data (T53, `e2e/demo.spec.ts`), and a fourth one on
 *   MESTOLO_E2E_WEEK_PORT (default MESTOLO_E2E_PORT + 4) for the typical week (T60, FIX-17:
 *   demo data, fake Bring!, `e2e/typical-week.spec.ts`).
 * - A static server for the hand-written fixture pages on MESTOLO_E2E_FIXTURE_PORT.
 * - Every browser request to other hosts is aborted (`e2e/support/test.ts`).
 * - The database is shared: tests run one at a time (workers: 1), every spec declares
 *   its own weeks and names in `e2e/support/data-registry.ts` (checked by the global
 *   setup), and tests that change data are tagged `@flow` and run only on "mobile"
 *   (the desktop project skips them).
 */
export default defineConfig({
  testDir: './e2e',
  // Only specs: `e2e/support/*.test.ts` are Vitest unit tests of the helpers.
  testMatch: '**/*.spec.ts',
  outputDir: './test-results',
  globalSetup: './e2e/support/global-setup.ts',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: true,
  timeout: 30_000,
  expect: { timeout: 5_000 },
  reporter: [['list'], ['html', { open: 'never', outputFolder: 'playwright-report' }]],
  use: {
    baseURL: APP_URL,
    locale: 'it-IT',
    timezoneId: 'Europe/Rome',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'mobile',
      use: {
        ...devices['Pixel 7'],
        browserName: 'chromium',
        viewport: { width: 390, height: 844 },
      },
    },
    {
      name: 'desktop',
      grepInvert: /@flow/,
      use: {
        ...devices['Desktop Chrome'],
        browserName: 'chromium',
        viewport: { width: 1440, height: 900 },
      },
    },
  ],
  webServer: [
    {
      command: 'python3 ../scripts/e2e_server.py',
      url: `${APP_URL}/api/health`,
      env: {
        MESTOLO_E2E_PORT: String(E2E_PORT),
        MESTOLO_E2E_FIXTURE_PORT: String(FIXTURE_PORT),
        MESTOLO_E2E_BRING_PORT: String(BRING_E2E_PORT),
        MESTOLO_E2E_DEMO_PORT: String(DEMO_E2E_PORT),
        MESTOLO_E2E_WEEK_PORT: String(WEEK_E2E_PORT),
      },
      reuseExistingServer: false,
      timeout: 180_000,
      stdout: 'pipe',
      stderr: 'pipe',
      gracefulShutdown: { signal: 'SIGTERM', timeout: 10_000 },
    },
    {
      command: `python3 -m http.server ${FIXTURE_PORT} --bind 127.0.0.1 --directory "${FIXTURE_PAGES_DIR}"`,
      url: `${FIXTURE_URL}/example-recipe.html`,
      reuseExistingServer: false,
      timeout: 30_000,
      stdout: 'ignore',
      stderr: 'pipe',
      gracefulShutdown: { signal: 'SIGTERM', timeout: 5_000 },
    },
  ],
});
