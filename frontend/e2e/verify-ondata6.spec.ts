/**
 * Wave-6 verifier (CLAUDE.md, "Verifica di fine ondata"): the plan UI (T21) and the pantry
 * page (T31) together, against the real backend, with client-side navigation only.
 *
 * Acceptance step 9 (PIANO.md §6, "un pasto «saltato» non scala la dispensa"): the T31
 * spec marks the meal "saltato" through the API and lets a minute pass on the clock to
 * make the cached pantry stale; here "Saltato" and "Annulla" are tapped on the plan card
 * and the pantry is reached with the navigation bar right away, so a mutation of the plan
 * that forgot `invalidateKitchen` (pantry prefix) would show the old estimate.
 */
import type { APIRequestContext, Page } from '@playwright/test';

import { addDays } from './support/data-registry';
import { setToday } from './support/clock';
import { t } from './support/i18n';
import { expectNoReload, navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';

const RECIPE = 'E2E V6 Focaccia della verifica';

async function goTo(page: Page, section: 'pantry' | 'plan'): Promise<void> {
  const link = page.getByRole('link', { name: t(`common:nav.${section}`), exact: true });
  await navigateByLink(page, link, `/${section}`);
}

async function flourRow(page: Page) {
  await page.getByRole('tab', { name: new RegExp(`^${t('pantry:tabs.long_life')}`) }).click();
  return page
    .getByRole('list', { name: t('pantry:list.label', { tab: t('pantry:tabs.long_life') }) })
    .getByRole('button')
    .filter({ hasText: 'Farina' });
}

async function setUp(request: APIRequestContext, monday: string): Promise<void> {
  const recipe = await request.post(`/api/recipes?today=${monday}`, {
    data: { title: RECIPE, category: 'other', servings: 2, ingredients_text: '400 g di farina' },
  });
  expect(recipe.status()).toBe(201);
  const recipeId = ((await recipe.json()) as { id: number }).id;
  const plan = await request.get(`/api/plan?today=${monday}&week=${monday}`);
  const { slots } = (await plan.json()) as { slots: { id: number; date: string; meal: string }[] };
  const dinner = slots.find((slot) => slot.date === monday && slot.meal === 'dinner')!.id;
  const planned = await request.patch(`/api/plan/slots/${dinner}?today=${monday}`, {
    data: { recipe_id: recipeId, people: 2, servings: 2, skipped: false },
  });
  expect(planned.status()).toBe(200);
  // "Ne ho circa 1 kg" on Monday (repeatable: a later alignment of the same day wins).
  const set = await request.post(`/api/pantry/product/events?today=${monday}&key=flour`, {
    data: { type: 'manual_set', quantity: { amount: 1000, unit: 'g' } },
  });
  expect(set.status()).toBe(201);
}

test('@flow "Saltato" nel piano: la dispensa torna su senza ricaricare; "Annulla" la riabbassa', async ({
  page,
  request,
  specData,
}) => {
  const monday = specData.weeks[0]!;
  await setUp(request, monday);
  await setToday(page, addDays(monday, 1)); // Tuesday: Monday's dinner is done
  await openApp(page, '/');

  await goTo(page, 'pantry');
  const flour = await flourRow(page);
  await expect(flour).toContainText(t('pantry:about', { quantity: '540 g' })); // 1000 − 400 × 1.15

  await goTo(page, 'plan');
  const dinner = page.locator(`[data-slot="${monday}:dinner"]`);
  await expect(dinner).toContainText(RECIPE);
  await dinner.getByRole('button', { name: new RegExp(`^${t('plan:skip.mark')}:`) }).click();
  await expect(dinner.getByText(t('plan:skip.skipped'), { exact: true })).toBeVisible();

  await goTo(page, 'pantry');
  await expect(await flourRow(page)).toContainText(t('pantry:about', { quantity: '1 kg' }));

  await goTo(page, 'plan');
  await dinner.getByRole('button', { name: new RegExp(`^${t('plan:skip.undo')}`) }).click();
  await expect(dinner.getByRole('button', { name: new RegExp(`^${t('plan:skip.mark')}:`) })).toBeVisible();

  await goTo(page, 'pantry');
  await expect(await flourRow(page)).toContainText(t('pantry:about', { quantity: '540 g' }));
  await expectNoReload(page);
});
