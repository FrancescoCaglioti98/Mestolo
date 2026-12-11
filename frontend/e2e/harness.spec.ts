/**
 * Proof that the harness helpers work in a real browser against the real app:
 * the projects (D7: Android Chrome at 390×844), the controlled clock and the tap
 * counter of PIANO.md §5.3. Read-only: it runs on both projects.
 */
import { addDays } from './support/data-registry';
import { advanceDays, browserToday, setToday } from './support/clock';
import { t } from './support/i18n';
import { openApp } from './support/navigation';
import { expect, test } from './support/test';

test('i progetti: telefono Android Chrome a 390×844, computer a 1440×900', async ({
  page,
}, testInfo) => {
  await openApp(page, '/');
  const userAgent = await page.evaluate(() => navigator.userAgent);
  if (testInfo.project.name === 'mobile') {
    expect(page.viewportSize()).toEqual({ width: 390, height: 844 });
    expect(userAgent).toMatch(/Android .*Chrome\/.* Mobile/);
  } else {
    expect(page.viewportSize()).toEqual({ width: 1440, height: 900 });
    expect(userAgent).not.toMatch(/Android|Mobile/);
  }
});

test('page.clock fa passare i giorni nel fuso del browser', async ({ page, specData }) => {
  const monday = specData.weeks[0]!;
  await setToday(page, monday, '23:30');
  const settings = page.waitForResponse((resp) => new URL(resp.url()).pathname === '/api/settings');
  await openApp(page, '/');
  expect(await browserToday(page)).toBe(monday);
  // The app runs under the fake clock too (it reached the backend with it).
  expect((await settings).status()).toBe(200);
  await expect(page.getByRole('heading', { level: 1, name: t('common:nav.today') })).toBeVisible();

  await advanceDays(page, 1);
  expect(await browserToday(page)).toBe(addDays(monday, 1));
  await advanceDays(page, 6);
  expect(await browserToday(page)).toBe(addDays(monday, 7));
});

test('il contatore dei tocchi conta i tocchi e scopre i clic non contati', async ({
  page,
  taps,
}) => {
  const backHome = page.getByRole('link', { name: t('common:notFound.backHome') });

  await openApp(page, '/non-esiste'); // opening the app: not counted
  await taps.navigate(backHome, '/'); // a navigation link: not counted
  await page.goBack(); // client-side history, no reload
  taps.moment('prova');
  await taps.tap(backHome, 'torna all’inizio');
  await expect(page).toHaveURL((url) => url.pathname === '/');
  expect(taps.total).toBe(1);
  await taps.expectAllTapsCounted();
  await taps.expectWithinBudget(1);

  // A click that bypasses the counter is found.
  await page.goBack();
  await backHome.click();
  await expect(taps.expectAllTapsCounted({ timeout: 1_000 })).rejects.toThrow(
    /bypassed the tap counter/,
  );
});
