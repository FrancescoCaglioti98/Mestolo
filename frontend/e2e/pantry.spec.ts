/**
 * Pantry (T31) against the real backend — the pantry part of the acceptance test
 * (PIANO.md §6):
 *
 * - the criterion of T31: add a mozzarella with an expiry date typed by hand (step 11,
 *   pantry part) and mark a staple as running low, with client-side navigation; the
 *   typical staples are proposed at first use and confirmed with one tap;
 * - steps 8 and 9 (pantry part): a day passes and the pantry scales the dose of the
 *   meal done; a meal marked "saltato" restores the estimate, "annulla" lowers it again.
 *
 * The pantry is global: the products, the recipe and the weeks of this spec are in
 * data-registry.ts. The plan meal and the "saltato" go through the API (the plan UI is
 * T21); the pantry is always read through the page.
 */
import type { APIRequestContext, Locator, Page } from '@playwright/test';

import { addDays } from './support/data-registry';
import { advanceDays, setToday } from './support/clock';
import { t } from './support/i18n';
import { expectNoReload, navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';
import { toast } from './support/toast';

const RECIPE = 'E2E T31 Risotto della dispensa';

function navLink(page: Page, section: 'pantry' | 'recipes'): Locator {
  return page.getByRole('link', { name: t(`common:nav.${section}`), exact: true });
}

async function goTo(page: Page, section: 'pantry' | 'recipes'): Promise<void> {
  await navigateByLink(page, navLink(page, section), section === 'pantry' ? '/pantry' : '/recipes');
}

function tab(page: Page, key: 'fresh' | 'stock' | 'long_life'): Locator {
  return page.getByRole('tab', { name: new RegExp(`^${t(`pantry:tabs.${key}`)}`) });
}

function row(page: Page, key: 'fresh' | 'stock' | 'long_life', name: string): Locator {
  return page
    .getByRole('list', { name: t('pantry:list.label', { tab: t(`pantry:tabs.${key}`) }) })
    .getByRole('button')
    .filter({ hasText: name });
}

/** A `YYYY-MM-DD` day as the page shows it in Italian ("6 mag"). */
function shortDay(day: string): string {
  const [y, m, d] = day.split('-').map(Number) as [number, number, number];
  return new Intl.DateTimeFormat('it', { day: 'numeric', month: 'short' }).format(new Date(y, m - 1, d));
}

function sheet(page: Page, title: string): Locator {
  return page.getByRole('dialog', { name: title });
}

test.describe('Dispensa', () => {
  test('@flow aggiungi mozzarella con scadenza, segna una scorta che sta finendo', async ({
    page,
    specData,
    captureScreenshot,
  }) => {
    const monday = specData.weeks[0]!;
    const expiry = addDays(monday, 3);
    await setToday(page, monday);
    await openApp(page, '/');
    await goTo(page, 'pantry');
    await expect(page.getByRole('heading', { level: 1, name: t('pantry:title') })).toBeVisible();

    // First use: the typical staples, one tap each (optional). Coffee is at home.
    const proposal = page.getByRole('group', { name: t('pantry:proposal.label') });
    await proposal.getByRole('button', { name: 'Caffè', exact: true }).click();
    await expect(toast(page, t('pantry:done.stock', { name: 'Caffè' }))).toBeVisible();
    await expect(proposal.getByRole('button', { name: 'Caffè', exact: true })).toHaveCount(0);

    // "Aggiungi": mozzarella from the catalog, 2 pieces, expiry date typed by hand.
    await page.getByRole('button', { name: t('pantry:add'), exact: true }).click();
    const add = sheet(page, t('pantry:addSheet.title'));
    await add.getByRole('searchbox', { name: t('pantry:addSheet.search') }).fill('mozzarella');
    await add
      .getByRole('list', { name: t('pantry:addSheet.results') })
      .getByRole('button', { name: 'Mozzarella', exact: true })
      .click();
    await add.getByRole('textbox', { name: t('pantry:addSheet.amount') }).fill('2');
    await add
      .getByRole('group', { name: t('pantry:addSheet.unit') })
      .getByRole('button', { name: t('pantry:units.piece') })
      .click();
    await add.getByLabel(t('pantry:addSheet.expiry')).fill(expiry);
    await add.getByRole('button', { name: t('pantry:addSheet.submit'), exact: true }).click();
    await expect(toast(page, t('pantry:done.added', { name: 'Mozzarella' }))).toBeVisible();
    await expect(add).toBeHidden();

    const mozzarella = row(page, 'fresh', 'Mozzarella');
    await expect(mozzarella).toContainText(t('pantry:state.atHome'));
    await expect(mozzarella).toContainText(t('pantry:expires', { day: shortDay(expiry) }));
    await mozzarella.click();
    const mozzarellaSheet = sheet(page, 'Mozzarella');
    await expect(mozzarellaSheet.getByLabel(t('pantry:sheet.expiry'))).toHaveValue(expiry);
    await mozzarellaSheet.getByRole('button', { name: t('common:actions.close') }).click();

    // A staple running low: one tap in its sheet.
    await tab(page, 'stock').click();
    const coffee = row(page, 'stock', 'Caffè');
    await expect(coffee).toContainText(t('pantry:state.ok'));
    await coffee.click();
    await sheet(page, 'Caffè').getByRole('button', { name: t('pantry:sheet.runningLow') }).click();
    await expect(toast(page, t('pantry:done.running_low', { name: 'Caffè' }))).toBeVisible();
    await expect(coffee).toContainText(t('pantry:state.runningLow'));

    // The main actions are in view at 390×844 without scrolling.
    await expect(page.getByRole('button', { name: t('pantry:add'), exact: true })).toBeInViewport();
    await expect(tab(page, 'long_life')).toBeInViewport();
    await waitForToastsToClose(page);
    await captureScreenshot('pantry');

    // Client-side navigation away and back: the page shows the same state.
    await goTo(page, 'recipes');
    await goTo(page, 'pantry');
    await tab(page, 'stock').click();
    await expect(row(page, 'stock', 'Caffè')).toContainText(t('pantry:state.runningLow'));
    await expect(row(page, 'fresh', 'Mozzarella')).toHaveCount(0); // hidden tab
    await tab(page, 'fresh').click();
    await expect(row(page, 'fresh', 'Mozzarella')).toContainText(t('pantry:state.atHome'));
    await expectNoReload(page);

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.mouse.move(1400, 880); // no hover left on the sidebar
    await captureScreenshot('pantry', { project: 'desktop' });
  });

  test('@flow passa un giorno: la dispensa scala; un pasto saltato la ripristina', async ({
    page,
    request,
    specData,
  }) => {
    const monday = specData.weeks[1]!;
    const tuesday = addDays(monday, 1);
    await setUpRiceAndDinner(request, monday);

    await setToday(page, monday);
    await openApp(page, '/');
    await goTo(page, 'pantry');
    await tab(page, 'long_life').click();
    const rice = row(page, 'long_life', 'Riso');
    await expect(rice).toContainText(t('pantry:about', { quantity: '1 kg' }));

    // Step 8: a day passes, Monday's dinner is done: 1000 g − 400 g × 1.15 (the margin).
    await advanceDays(page, 1);
    await goTo(page, 'recipes');
    await goTo(page, 'pantry');
    await tab(page, 'long_life').click();
    await expect(rice).toContainText(t('pantry:about', { quantity: '540 g' }));

    // Step 9: the meal marked "saltato" (plan API, T21 brings the button) restores it.
    const dinner = await dinnerSlot(request, monday, tuesday);
    await setSkipped(request, dinner, true, tuesday);
    await refreshByNavigation(page);
    await expect(rice).toContainText(t('pantry:about', { quantity: '1 kg' }));

    await setSkipped(request, dinner, false, tuesday);
    await refreshByNavigation(page);
    await expect(rice).toContainText(t('pantry:about', { quantity: '540 g' }));
    await expectNoReload(page);
  });
});

// --- helpers ------------------------------------------------------------------------------

/** Let the toasts expire (the browser clock is fake) so the screenshot shows the page. */
async function waitForToastsToClose(page: Page): Promise<void> {
  await page.clock.fastForward(6_000);
  const viewport = page.getByRole('region', { name: t('common:toast.viewport').replace('{hotkey}', 'F8') });
  await expect(viewport.getByRole('listitem')).toHaveCount(0);
}

async function setUpRiceAndDinner(request: APIRequestContext, monday: string): Promise<void> {
  const recipe = await request.post(`/api/recipes?today=${monday}`, {
    data: {
      title: RECIPE,
      category: 'first_course',
      servings: 2,
      tags: [],
      ingredients_text: '200 g di riso\nsale q.b.',
      steps_text: 'Tostate il riso.',
    },
  });
  expect(recipe.status()).toBe(201);
  const recipeId = ((await recipe.json()) as { id: number }).id;
  const slotId = await dinnerSlot(request, monday, monday);
  const planned = await request.patch(`/api/plan/slots/${slotId}?today=${monday}`, {
    data: { recipe_id: recipeId, people: 4, servings: 4 },
  });
  expect(planned.status()).toBe(200);
  const bought = await request.post(`/api/pantry/products?today=${monday}`, {
    data: { ingredient_id: 'rice', quantity: { amount: 1000, unit: 'g' } },
  });
  expect(bought.status()).toBe(201);
}

async function dinnerSlot(request: APIRequestContext, monday: string, today: string): Promise<number> {
  const response = await request.get(`/api/plan?today=${today}&week=${monday}`);
  expect(response.status()).toBe(200);
  const { slots } = (await response.json()) as { slots: { id: number; date: string; meal: string }[] };
  return slots.find((slot) => slot.date === monday && slot.meal === 'dinner')!.id;
}

async function setSkipped(request: APIRequestContext, slotId: number, skipped: boolean, today: string) {
  const response = await request.patch(`/api/plan/slots/${slotId}?today=${today}`, { data: { skipped } });
  expect(response.status()).toBe(200);
}

/**
 * The plan changed through the API, not through the app (which would call
 * `invalidateKitchen`): let a minute pass so the cached pantry is stale, then come back
 * with client-side navigation.
 */
async function refreshByNavigation(page: Page): Promise<void> {
  await page.clock.fastForward('01:00');
  await goTo(page, 'recipes');
  await goTo(page, 'pantry');
  await tab(page, 'long_life').click();
}
