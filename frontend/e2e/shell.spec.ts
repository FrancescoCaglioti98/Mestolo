/**
 * Shell and design system (T04) against the real backend: the five sections reached
 * with client-side navigation, the settings menu of the bar (a change that persists),
 * the /design page, touch targets ≥ 44 px and no horizontal scrolling (PIANO.md §5.1).
 *
 * The settings are global state of the shared E2E database: the test that changes them
 * runs only on "mobile" (`@flow`) and puts the defaults back after itself.
 */
import type { APIRequestContext, Page } from '@playwright/test';

import { t } from './support/i18n';
import { navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';
import { toast } from './support/toast';

const SECTIONS = [
  { id: 'today', path: '/' },
  { id: 'plan', path: '/plan' },
  { id: 'recipes', path: '/recipes' },
  { id: 'shopping', path: '/shopping' },
  { id: 'pantry', path: '/pantry' },
] as const;

/** Sections that are no longer a placeholder (their own specs test them): all of them since T51. */
const BUILT_SECTIONS: ReadonlySet<string> = new Set(['today', 'recipes', 'plan', 'shopping', 'pantry']);

const DEFAULT_SETTINGS = { household_size: 1, language: 'it', bring_list: null };

/** Interactive elements that are rendered and smaller than 44×44 px (sr-only ones excluded). */
async function smallTouchTargets(page: Page): Promise<string[]> {
  return page.evaluate(() => {
    const found: string[] = [];
    for (const el of document.querySelectorAll<HTMLElement>('a, button, input, [role="tab"]')) {
      const rect = el.getBoundingClientRect();
      const style = getComputedStyle(el);
      if (rect.width <= 1 || rect.height <= 1 || style.visibility === 'hidden') continue; // not rendered
      if (style.clip.startsWith('rect(0')) continue; // visually hidden (sr-only skip link)
      if (rect.width < 43.5 || rect.height < 43.5) {
        const name = el.getAttribute('aria-label') ?? el.textContent?.trim() ?? el.tagName;
        found.push(`${name} (${Math.round(rect.width)}×${Math.round(rect.height)})`);
      }
    }
    return found;
  });
}

async function expectNoHorizontalScroll(page: Page): Promise<void> {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow, 'the page scrolls horizontally').toBeLessThanOrEqual(0);
}

function settingsButton(page: Page, lang: 'it' | 'en' = 'it') {
  return page.getByRole('button', { name: t('settings:menu.open', {}, lang), exact: true });
}

async function openSettings(page: Page) {
  await settingsButton(page).click();
  const sheet = page.getByRole('dialog', { name: t('settings:menu.title') });
  await expect(sheet).toBeVisible();
  return sheet;
}

async function resetSettings(request: APIRequestContext): Promise<void> {
  const response = await request.patch('/api/settings', { data: DEFAULT_SETTINGS });
  expect(response.status()).toBe(200);
}

test('le cinque voci si raggiungono con la navigazione lato client', async ({
  page,
  captureScreenshot,
}) => {
  await openApp(page, '/');
  await expect(page.getByRole('heading', { level: 1, name: t('common:nav.today') })).toBeVisible();
  await captureScreenshot('shell');

  for (const section of [...SECTIONS.slice(1), SECTIONS[0]]) {
    const name = t(`common:nav.${section.id}`);
    // Only the navigation of this viewport is visible (bottom bar or sidebar).
    await navigateByLink(page, page.getByRole('link', { name, exact: true }), section.path);
    await expect(page.getByRole('heading', { level: 1, name })).toBeVisible();
    await expect(page.getByRole('link', { name, exact: true })).toHaveAttribute('aria-current', 'page');
    if (!BUILT_SECTIONS.has(section.id)) {
      await expect(page.getByRole('heading', { level: 2, name: t('common:placeholder.title') })).toBeVisible();
      // A placeholder has no buttons without a flow.
      await expect(page.getByRole('main').getByRole('button')).toHaveCount(0);
    }
    expect(await smallTouchTargets(page)).toEqual([]);
    await expectNoHorizontalScroll(page);
  }

  // The navigation and the settings menu are in view without scrolling.
  for (const section of SECTIONS) {
    await expect(page.getByRole('link', { name: t(`common:nav.${section.id}`), exact: true })).toBeInViewport();
  }
  await expect(settingsButton(page)).toBeInViewport();
  expect(await smallTouchTargets(page)).toEqual([]);
  await expectNoHorizontalScroll(page);
});

test('il menu impostazioni mostra persone di casa e lingua, senza Bring! senza credenziali', async ({
  page,
  captureScreenshot,
}) => {
  await openApp(page, '/');
  const sheet = await openSettings(page);
  const household = sheet.getByRole('group', { name: t('settings:household.label') });
  await expect(household).toBeInViewport();
  await expect(sheet.getByRole('button', { name: t('settings:language.it') })).toHaveAttribute(
    'aria-pressed',
    'true',
  );
  await expect(sheet.getByRole('button', { name: t('settings:language.en') })).toBeInViewport();
  await expect(sheet.getByLabel(t('settings:bring.label'))).toHaveCount(0);
  expect(await smallTouchTargets(page)).toEqual([]);
  await captureScreenshot('settings-menu');

  await page.keyboard.press('Escape');
  await expect(sheet).toBeHidden();
  await expect(settingsButton(page)).toBeFocused();
});

test('la pagina /design mostra i componenti, il foglio, il dialogo e le notifiche', async ({
  page,
  captureScreenshot,
}) => {
  await openApp(page, '/design');
  await expect(page.getByRole('heading', { level: 1, name: t('design:title') })).toBeVisible();
  await captureScreenshot('design');
  await captureScreenshot('design-full', { fullPage: true });
  expect(await smallTouchTargets(page)).toEqual([]);
  await expectNoHorizontalScroll(page);

  await page.getByRole('button', { name: t('design:overlays.openSheet') }).click();
  const sheet = page.getByRole('dialog', { name: t('design:overlays.sheetTitle') });
  await expect(sheet.getByRole('button', { name: t('design:overlays.confirm') })).toBeInViewport();
  await captureScreenshot('design-sheet');
  await sheet.getByRole('button', { name: t('design:overlays.confirm') }).click();
  await expect(sheet).toBeHidden();

  await page.getByRole('button', { name: t('design:overlays.openDialog') }).click();
  const dialog = page.getByRole('dialog', { name: t('design:overlays.dialogTitle') });
  await dialog.getByRole('button', { name: t('common:actions.cancel') }).click();
  await expect(dialog).toBeHidden();

  await page.getByRole('button', { name: t('design:overlays.showToast') }).click();
  const saved = toast(page, t('design:overlays.toastTitle'));
  await expect(saved).toBeVisible();
  await saved.getByRole('button', { name: t('common:actions.undo') }).click();
  await expect(toast(page, t('design:overlays.toastUndone'))).toBeVisible();
  await expect(saved).toHaveCount(0);
});

test.describe('impostazioni che cambiano il database', () => {
  test.afterEach(async ({ request }) => {
    await resetSettings(request);
  });

  test('@flow le persone di casa cambiano al tocco e restano dopo il ricaricamento', async ({
    page,
    request,
  }) => {
    await resetSettings(request);
    await openApp(page, '/');
    let sheet = await openSettings(page);
    const household = sheet.getByRole('group', { name: t('settings:household.label') });
    await expect(household).toContainText(t('settings:household.count_one', { count: 1 }));

    const saved = page.waitForResponse(
      (resp) => new URL(resp.url()).pathname === '/api/settings' && resp.request().method() === 'PATCH',
    );
    await household.getByRole('button', { name: t('settings:household.increase') }).click();
    await expect(household).toContainText(t('settings:household.count_other', { count: 2 }));
    expect((await saved).status()).toBe(200);
    await page.keyboard.press('Escape');

    // Client-side navigation keeps the value (cache refreshed after the change).
    await navigateByLink(page, page.getByRole('link', { name: t('common:nav.plan'), exact: true }), '/plan');
    sheet = await openSettings(page);
    await expect(sheet.getByRole('group', { name: t('settings:household.label') })).toContainText(
      t('settings:household.count_other', { count: 2 }),
    );

    // A reload reads it from the server.
    await page.reload();
    sheet = await openSettings(page);
    await expect(sheet.getByRole('group', { name: t('settings:household.label') })).toContainText(
      t('settings:household.count_other', { count: 2 }),
    );
    expect(await (await request.get('/api/settings')).json()).toMatchObject({ household_size: 2 });
  });

  test('@flow la lingua cambia subito tutta l’interfaccia e viene salvata', async ({
    page,
    request,
  }) => {
    await resetSettings(request);
    await openApp(page, '/');
    const sheet = await openSettings(page);
    await sheet.getByRole('button', { name: t('settings:language.en') }).click();
    await expect(page.getByRole('dialog', { name: t('settings:menu.title', {}, 'en') })).toBeVisible();
    await expect(page.locator('html')).toHaveAttribute('lang', 'en');
    await page.keyboard.press('Escape');
    await expect(page.getByRole('heading', { level: 1, name: t('common:nav.today', {}, 'en') })).toBeVisible();
    await navigateByLink(
      page,
      page.getByRole('link', { name: t('common:nav.recipes', {}, 'en'), exact: true }),
      '/recipes',
    );
    await expect(page.getByRole('heading', { level: 1, name: t('common:nav.recipes', {}, 'en') })).toBeVisible();
    await expect
      .poll(async () => (await (await request.get('/api/settings')).json()).language)
      .toBe('en');

    // Without the local copy (a new browser), the app still starts in the saved language.
    await page.evaluate(() => localStorage.clear());
    await page.reload();
    await expect(page.getByRole('heading', { level: 1, name: t('common:nav.recipes', {}, 'en') })).toBeVisible();
  });
});
