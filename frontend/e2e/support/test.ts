/**
 * The `test` every E2E spec imports (instead of `@playwright/test`):
 *
 *   import { expect, test } from './support/test';
 *
 * It adds:
 * - **network isolation**: every browser request to a host other than the E2E app
 *   server and the fixture server is aborted and recorded in `blockedRequests`;
 *   by default the test then fails (`failOnExternalRequest`, an option a spec can
 *   turn off with `test.use({ failOnExternalRequest: false })` to inspect them);
 * - `captureScreenshot(name)`: saves `screenshots/<project>/<name>.png` (390×844 on
 *   "mobile", 1440×900 on "desktop") and attaches it to the report;
 * - `specData`: the weeks and names this spec owns (`data-registry.ts`);
 * - `taps`: counts the taps asked by Mestolo along a flow (`taps.ts`, PIANO.md §5.3).
 */
import fs from 'node:fs/promises';
import path from 'node:path';

import { test as base, expect } from '@playwright/test';

import { dataFor, type SpecData } from './data-registry';
import { E2E_DIR, isAllowedUrl, SCREENSHOT_DIR } from './env';
import { TapCounter } from './taps';

export interface ScreenshotOptions {
  /**
   * Capture the whole scrollable page. Off by default: with a fixed bottom bar a
   * full-page capture shows the bar in the middle of the page (LEZIONI §7).
   */
  fullPage?: boolean;
  /**
   * Folder (project) to save into, instead of the running project: for a `@flow` test
   * (run only in "mobile") that sets a desktop viewport with `test.use`.
   */
  project?: 'mobile' | 'desktop';
}

export type ScreenshotFn = (name: string, options?: ScreenshotOptions) => Promise<string>;

interface Options {
  /** Fail the test if the browser tried to reach an external host (default true). */
  failOnExternalRequest: boolean;
}

interface Fixtures {
  /** URLs the browser tried to load from external hosts during the test (all aborted). */
  blockedRequests: string[];
  captureScreenshot: ScreenshotFn;
  specData: SpecData;
  taps: TapCounter;
}

const SCREENSHOT_NAME = /^[a-z0-9][a-z0-9-]*$/;

export const test = base.extend<Fixtures & Options>({
  failOnExternalRequest: [true, { option: true }],

  // eslint-disable-next-line no-empty-pattern -- Playwright requires a destructuring pattern
  blockedRequests: async ({}, use) => {
    await use([]);
  },

  context: async ({ context, blockedRequests, failOnExternalRequest }, use) => {
    await context.route('**/*', async (route) => {
      const url = route.request().url();
      if (isAllowedUrl(url)) {
        await route.continue();
        return;
      }
      blockedRequests.push(url);
      await route.abort('blockedbyclient');
    });
    await context.routeWebSocket(/.*/, async (ws) => {
      if (isAllowedUrl(ws.url())) {
        ws.connectToServer();
        return;
      }
      blockedRequests.push(ws.url());
      await ws.close({ code: 1008, reason: 'external hosts are blocked in E2E tests' });
    });

    await use(context);

    if (failOnExternalRequest) {
      expect(
        blockedRequests,
        'the browser tried to reach external hosts (blocked); serve the resource locally or ' +
          'use test.use({ failOnExternalRequest: false }) in a test that expects it',
      ).toEqual([]);
    }
  },

  // eslint-disable-next-line no-empty-pattern -- Playwright requires a destructuring pattern
  specData: async ({}, use, testInfo) => {
    await use(dataFor(path.relative(E2E_DIR, testInfo.file).split(path.sep).join('/')));
  },

  taps: async ({ page }, use, testInfo) => {
    await use(await TapCounter.install(page, testInfo));
  },

  captureScreenshot: async ({ page }, use, testInfo) => {
    await use(async (name, options = {}) => {
      if (!SCREENSHOT_NAME.test(name)) {
        throw new Error(`screenshot name must be kebab-case (got "${name}")`);
      }
      const folder = options.project ?? testInfo.project.name;
      const file = path.join(SCREENSHOT_DIR, folder, `${name}.png`);
      await fs.mkdir(path.dirname(file), { recursive: true });
      await page.screenshot({
        path: file,
        fullPage: options.fullPage ?? false,
        animations: 'disabled',
        caret: 'hide',
        scale: 'css',
      });
      await testInfo.attach(`${folder}-${name}`, {
        path: file,
        contentType: 'image/png',
      });
      return file;
    });
  },
});

export { expect };
