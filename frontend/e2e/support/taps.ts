/**
 * The `taps` fixture of `test.ts`: walks a flow and counts the taps asked by Mestolo
 * (PIANO.md §5.3; step 12 of the acceptance test, §6).
 *
 *   test('settimana tipo @flow', async ({ page, taps }) => {
 *     await openApp(page, '/');                       // opening the app: not counted
 *     taps.moment('Domenica, pianificazione');
 *     await taps.navigate('Piano', '/plan');          // navigation entry: not counted
 *     await taps.tap(page.getByRole('button', { name: t('plan:propose') }), 'Proponimi');
 *     await taps.type(page.getByLabel(...), '2', 'ospiti');
 *     ...
 *     await taps.expectWithinBudget();                 // fails above WEEK_TAP_BUDGET (15)
 *   });
 *
 * Guard: every primary pointer press in the page is recorded; `expectAllTapsCounted`
 * (also run by `expectWithinBudget`) fails if the spec clicked something without going
 * through `tap` or `navigate`, so the total can never be lower than what the user did.
 */
import type { Locator, Page, TestInfo } from '@playwright/test';

import { expect } from '@playwright/test';

import { navigateByLink } from './navigation';
import { TapLog, WEEK_TAP_BUDGET } from './tap-log';

const BINDING = '__mestoloE2ePointerDown';

export class TapCounter {
  readonly log = new TapLog();
  private pointerDowns = 0;
  private navigations = 0;

  private constructor(
    private readonly page: Page,
    private readonly testInfo: TestInfo,
  ) {}

  /** Record every primary pointer press of every document the page loads. */
  static async install(page: Page, testInfo: TestInfo): Promise<TapCounter> {
    const counter = new TapCounter(page, testInfo);
    await page.exposeFunction(BINDING, () => {
      counter.pointerDowns += 1;
    });
    await page.addInitScript((binding) => {
      window.addEventListener(
        'pointerdown',
        (event) => {
          if (!event.isPrimary) return;
          const notify = (window as unknown as Record<string, () => void>)[binding];
          void notify?.();
        },
        { capture: true },
      );
    }, BINDING);
    return counter;
  }

  /** Start a moment of §5.3: the following actions are counted under it. */
  moment(name: string): void {
    this.log.setMoment(name);
  }

  /** A tap asked by Mestolo: click `locator` and count it. */
  async tap(locator: Locator, label: string): Promise<void> {
    this.log.record('tap', label);
    await locator.click();
  }

  /** A typing asked by Mestolo: fill `locator` with `text` and count it once. */
  async type(locator: Locator, text: string, label: string): Promise<void> {
    this.log.record('type', label);
    await locator.fill(text);
  }

  /** A navigation entry (not counted, §5.3): client-side `navigateByLink`. */
  async navigate(link: Locator | string | RegExp, expectedPath: string | RegExp): Promise<void> {
    this.navigations += 1;
    await navigateByLink(this.page, link, expectedPath);
  }

  get total(): number {
    return this.log.total;
  }

  /** Fails if the page saw pointer presses that were neither counted taps nor navigations. */
  async expectAllTapsCounted(options: { timeout?: number } = {}): Promise<void> {
    const expected = this.log.tapCount + this.navigations;
    await expect
      .poll(() => this.pointerDowns, {
        message: 'a click bypassed the tap counter: use taps.tap() or taps.navigate()',
        timeout: options.timeout ?? 5_000,
      })
      .toBe(expected);
  }

  /** Attach the report and fail if the total is above `budget` (default 15, §6 step 12). */
  async expectWithinBudget(budget = WEEK_TAP_BUDGET): Promise<void> {
    await this.expectAllTapsCounted();
    await this.testInfo.attach('tocchi', {
      body: this.log.report(budget),
      contentType: 'text/plain',
    });
    this.log.assertWithinBudget(budget);
  }
}
