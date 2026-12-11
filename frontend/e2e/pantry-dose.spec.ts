/**
 * FIX-12 (PIANO.md §0 D11, §4.8): a done meal counts in the pantry with its recipe as it
 * was when it was cooked. Editing the recipe afterwards ("next time less quinoa") does
 * not bring anything back into the pantry. Against the real backend, with client-side
 * navigation only (pantry → recipe book → editor → pantry), so the editor's save must
 * send the client's `today` and invalidate the pantry.
 */
import type { APIRequestContext, Page } from '@playwright/test';

import { addDays } from './support/data-registry';
import { setToday } from './support/clock';
import { t } from './support/i18n';
import { expectNoReload, navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';
import { toast } from './support/toast';

const RECIPE = 'E2E FIX-12 Insalata di quinoa';

async function goTo(page: Page, section: 'pantry' | 'recipes'): Promise<void> {
  const link = page.getByRole('link', { name: t(`common:nav.${section}`), exact: true });
  await navigateByLink(page, link, `/${section}`);
}

async function quinoaRow(page: Page) {
  await page.getByRole('tab', { name: new RegExp(`^${t('pantry:tabs.long_life')}`) }).click();
  return page
    .getByRole('list', { name: t('pantry:list.label', { tab: t('pantry:tabs.long_life') }) })
    .getByRole('button')
    .filter({ hasText: 'Quinoa' });
}

async function setUp(request: APIRequestContext, monday: string): Promise<void> {
  const recipe = await request.post(`/api/recipes?today=${monday}`, {
    data: { title: RECIPE, category: 'other', servings: 2, ingredients_text: '200 g di quinoa' },
  });
  expect(recipe.status()).toBe(201);
  const recipeId = ((await recipe.json()) as { id: number }).id;
  const plan = await request.get(`/api/plan?today=${monday}&week=${monday}`);
  const { slots } = (await plan.json()) as { slots: { id: number; date: string; meal: string }[] };
  const dinner = slots.find((slot) => slot.date === monday && slot.meal === 'dinner')!.id;
  const planned = await request.patch(`/api/plan/slots/${dinner}?today=${monday}`, {
    data: { recipe_id: recipeId, people: 4, servings: 4, skipped: false },
  });
  expect(planned.status()).toBe(200);
  const set = await request.post(`/api/pantry/product/events?today=${monday}&key=quinoa`, {
    data: { type: 'manual_set', quantity: { amount: 1000, unit: 'g' } },
  });
  expect(set.status()).toBe(201);
}

test('@flow la ricetta modificata dopo il pasto non riporta nulla in dispensa', async ({
  page,
  request,
  specData,
}) => {
  const monday = specData.weeks[0]!;
  await setUp(request, monday);
  await setToday(page, addDays(monday, 1)); // Tuesday: Monday's dinner is done
  await openApp(page, '/');

  await goTo(page, 'pantry');
  await expect(await quinoaRow(page)).toContainText(t('pantry:about', { quantity: '540 g' })); // 1000 − 400 × 1.15

  // "Next time less quinoa": the recipe is edited after the dinner.
  await goTo(page, 'recipes');
  const result = page.getByRole('list', { name: t('recipes:list.results') }).getByRole('link').filter({ hasText: RECIPE });
  await navigateByLink(page, result, /\/recipes\/\d+$/);
  await navigateByLink(page, page.getByRole('link', { name: t('recipes:detail.edit') }), /\/recipes\/\d+\/edit$/);
  await page.getByLabel(t('recipes:editor.ingredients'), { exact: true }).fill('100 g di quinoa');
  await page.getByRole('button', { name: t('recipes:editor.save') }).click();
  await expect(page).toHaveURL(/\/recipes\/\d+$/);
  await expect(toast(page, t('recipes:editor.saved'))).toBeVisible();

  // Monday's dinner used what it used: the estimate does not go up.
  await goTo(page, 'pantry');
  await expect(await quinoaRow(page)).toContainText(t('pantry:about', { quantity: '540 g' }));
  await expectNoReload(page);
});
