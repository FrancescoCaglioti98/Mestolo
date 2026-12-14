/**
 * Demo data (T53, PIANO.md §8) against the real backend: "Carica dati di esempio" in the
 * empty recipe book, then the shopping list, the pantry and "Proponimi" work with the
 * loaded data (CA), reached with client-side navigation only (after `openApp`): the
 * shopping list was read empty before the load, so it shows the items only if the button
 * invalidated the kitchen queries (`invalidateKitchen`).
 *
 * The button shows only with an empty recipe book, which the shared E2E database never
 * has: this spec runs on the third app server of `scripts/e2e_server.py` (its own empty
 * database, `DEMO_APP_URL`). The demo content is `backend/app/seed/demo.yaml`, placed
 * around the browser's day: the weeks of this spec are in data-registry.ts.
 */
import type { Locator, Page } from '@playwright/test';

import { addDays } from './support/data-registry';
import { setToday } from './support/clock';
import { DEMO_APP_URL } from './support/env';
import { t } from './support/i18n';
import { expectNoReload, navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';
import { toast } from './support/toast';

test.use({ baseURL: DEMO_APP_URL });

type Section = 'recipes' | 'shopping' | 'pantry' | 'plan';
const PATHS: Record<Section, string> = {
  recipes: '/recipes',
  shopping: '/shopping',
  pantry: '/pantry',
  plan: '/plan',
};

async function goTo(page: Page, section: Section): Promise<void> {
  const link = page.getByRole('link', { name: t(`common:nav.${section}`), exact: true });
  await navigateByLink(page, link, PATHS[section]);
}

function pantryList(page: Page, tab: 'fresh' | 'stock' | 'long_life'): Locator {
  return page.getByRole('list', { name: t('pantry:list.label', { tab: t(`pantry:tabs.${tab}`) }) });
}

test.describe('Dati di esempio', () => {
  test('@flow "Carica dati di esempio": ricettario, spesa, dispensa e Proponimi', async ({
    page,
    specData,
    captureScreenshot,
  }) => {
    test.setTimeout(60_000);
    // Wednesday of the current week: the past week and this one are the spec's weeks.
    const [pastMonday, monday] = specData.weeks as [string, string];
    expect(addDays(pastMonday, 7)).toBe(monday);
    const today = addDays(monday, 2);
    await setToday(page, today);

    // The empty shopping list, read (and cached) before the load.
    await openApp(page, '/shopping');
    await expect(page.getByRole('heading', { name: t('shopping:empty.title') })).toBeVisible();

    // The empty recipe book offers the button, in view without scrolling.
    await goTo(page, 'recipes');
    const load = page.getByRole('button', { name: t('demo:load') });
    await expect(load).toBeInViewport({ ratio: 1 });
    await captureScreenshot('demo-empty-recipe-book');
    await page.setViewportSize({ width: 1440, height: 900 });
    await expect(load).toBeInViewport({ ratio: 1 });
    await captureScreenshot('demo-empty-recipe-book', { project: 'desktop' });
    await page.setViewportSize({ width: 390, height: 844 });

    const answer = page.waitForResponse(
      (r) => r.url().includes(`/api/demo?today=${today}`) && r.request().method() === 'POST',
    );
    await load.click();
    const report = (await (await answer).json()) as { recipes: number; meals: number };
    expect(report.recipes).toBeGreaterThanOrEqual(16);
    expect(report.meals).toBeGreaterThan(14);
    const done = toast(page, t('demo:done'));
    await expect(done).toBeVisible();
    const recipes = page.getByRole('list', { name: t('recipes:list.results') });
    await expect(recipes.getByRole('link')).toHaveCount(report.recipes);
    await expect(load).toBeHidden(); // only with an empty recipe book
    // The toast sits on the bottom bar: close it before moving on.
    await done.getByRole('button', { name: t('common:actions.close') }).click();
    await expect(done).toBeHidden();
    await captureScreenshot('demo-loaded-recipe-book');

    // The shopping list wrote itself: items to buy for the dinners until Sunday.
    await goTo(page, 'shopping');
    await expect(page.getByRole('heading', { name: t('shopping:empty.title') })).toBeHidden();
    const toBuy = page.getByRole('list', { name: t('shopping:toBuy.label', { aisle: t('shopping:aisles.meat') }) });
    await expect(toBuy.locator('[data-item]').first()).toBeVisible();
    await expect(page.locator('[data-item]')).not.toHaveCount(0);
    await captureScreenshot('demo-shopping');

    // The pantry is started: stocks and long-life products with an estimate ("circa …").
    await goTo(page, 'pantry');
    await page.getByRole('tab', { name: new RegExp(`^${t('pantry:tabs.stock')}`) }).click();
    await expect(pantryList(page, 'stock').getByRole('button').filter({ hasText: 'Sale' })).toBeVisible();
    await page.getByRole('tab', { name: new RegExp(`^${t('pantry:tabs.long_life')}`) }).click();
    const spaghetti = pantryList(page, 'long_life').getByRole('button').filter({ hasText: 'Spaghetti' });
    await expect(spaghetti).toContainText(t('pantry:about', { quantity: '' }).trim());
    await captureScreenshot('demo-pantry');

    // "Proponimi" proposes the empty lunches from today (Wednesday → Sunday).
    await goTo(page, 'plan');
    await expect(page.locator('[data-slot]')).toHaveCount(14);
    await page.getByRole('button', { name: t('plan:proposals.propose') }).click();
    await expect(page.locator('[data-draft="true"]')).toHaveCount(5);
    await captureScreenshot('demo-plan-proposals');
    await expectNoReload(page);
  });
});
