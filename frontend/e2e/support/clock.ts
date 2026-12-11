/**
 * Controlled browser clock (`page.clock`, PIANO.md §6): "today" is decided by the
 * client (CLAUDE.md, "Date"), so a spec moves the days by moving the browser clock.
 *
 *   await setToday(page, specData.weeks[0]!);   // before openApp
 *   await openApp(page, '/');
 *   await advanceDays(page, 1);                  // a day passes (timers fire)
 *   expect(await browserToday(page)).toBe(addDays(specData.weeks[0]!, 1));
 *
 * Use only days inside the weeks the spec registered in `data-registry.ts`.
 */
import type { Page } from '@playwright/test';

const DAY_MS = 86_400_000;
const ISO_DAY = /^\d{4}-\d{2}-\d{2}$/;
const TIME = /^\d{2}:\d{2}$/;

/**
 * Install the fake clock at `day` (`YYYY-MM-DD`) and `time` (`HH:MM`) **in the
 * browser's time zone** (`timezoneId` of the Playwright config, Europe/Rome), not
 * in the time zone of the Node process. Call it before `openApp`.
 */
export async function setToday(page: Page, day: string, time = '12:00'): Promise<void> {
  if (!ISO_DAY.test(day)) throw new Error(`setToday: day must be YYYY-MM-DD, got "${day}"`);
  if (!TIME.test(time)) throw new Error(`setToday: time must be HH:MM, got "${time}"`);
  const epochMs = await page.evaluate(
    ([d, t]) => {
      const [y, m, dd] = d.split('-').map(Number) as [number, number, number];
      const [hh, mm] = t.split(':').map(Number) as [number, number];
      return new Date(y, m - 1, dd, hh, mm).getTime();
    },
    [day, time] as const,
  );
  await page.clock.install({ time: epochMs });
}

/** Let `days` whole days pass on the browser clock (due timers fire on the way). */
export async function advanceDays(page: Page, days: number): Promise<void> {
  if (!Number.isInteger(days) || days <= 0) {
    throw new Error(`advanceDays: days must be a positive integer, got ${days}`);
  }
  await page.clock.fastForward(days * DAY_MS);
}

/** The browser's local date (`YYYY-MM-DD`): the "today" the app sends to the API. */
export async function browserToday(page: Page): Promise<string> {
  return page.evaluate(() => {
    const now = new Date();
    const pad = (n: number) => String(n).padStart(2, '0');
    return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
  });
}
