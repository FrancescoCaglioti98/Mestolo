/**
 * Meal cards (T50, PIANO.md §4.9) against the real backend, with client-side navigation
 * only and the browser clock (`page.clock`) to let the days pass.
 *
 * Acceptance step 8 (PIANO.md §6), the card part: a day passes and the meals of Monday
 * count as done; on "Oggi" the card of the dinner gets 👍 and a fresh product "finito"
 * (the pantry shows it finished, the recipe page counts the 👍 and the stars); the card
 * of the lunch is ignored: two days after the meal it is gone and its fresh product is
 * "da controllare" in the pantry (incerto), never "finito", and the list asks to check it
 * before going out.
 */
import type { APIRequestContext, Page } from '@playwright/test';

import { advanceDays, setToday } from './support/clock';
import { addDays } from './support/data-registry';
import { t } from './support/i18n';
import { expectNoReload, navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';
import { toast } from './support/toast';

const DINNER = 'E2E T50 Lasagne della card';
const LUNCH = 'E2E T50 Frittata dimenticata';

async function goTo(page: Page, section: 'today' | 'pantry' | 'recipes' | 'shopping'): Promise<void> {
  const link = page.getByRole('link', {
    name: t(`common:nav.${section}`),
    exact: true,
  });
  await navigateByLink(page, link, section === 'today' ? '/' : `/${section}`);
}

function card(page: Page, title: string) {
  return page.getByRole('group', { name: t('cards:label', { title }) });
}

function checkRow(page: Page, key: string) {
  return page.getByRole('list', { name: t('shopping:check.label') }).locator(`[data-item="${key}"]`);
}

async function freshRow(page: Page, name: string) {
  await page.getByRole('tab', { name: new RegExp(`^${t('pantry:tabs.fresh')}`) }).click();
  return page
    .getByRole('list', {
      name: t('pantry:list.label', { tab: t('pantry:tabs.fresh') }),
    })
    .getByRole('button')
    .filter({ hasText: name });
}

async function createRecipe(request: APIRequestContext, monday: string, title: string, line: string) {
  const recipe = await request.post(`/api/recipes?today=${monday}`, {
    data: { title, category: 'other', servings: 2, ingredients_text: line },
  });
  expect(recipe.status()).toBe(201);
  return ((await recipe.json()) as { id: number }).id;
}

async function plan(request: APIRequestContext, monday: string, recipeId: number, date: string, meal: string) {
  const week = await request.get(`/api/plan?today=${monday}&week=${monday}`);
  const { slots } = (await week.json()) as {
    slots: { id: number; date: string; meal: string }[];
  };
  const slot = slots.find((s) => s.date === date && s.meal === meal)!.id;
  const patched = await request.patch(`/api/plan/slots/${slot}?today=${monday}`, {
    data: { recipe_id: recipeId, people: 2, servings: 2, skipped: false },
  });
  expect(patched.status()).toBe(200);
}

/**
 * Monday: the dinner uses marjoram, the lunch dill ("q.b."); both bought on Monday.
 * The lunch comes back on Thursday, so the shopping list cares about the dill.
 */
async function setUp(request: APIRequestContext, monday: string): Promise<void> {
  await plan(request, monday, await createRecipe(request, monday, DINNER, 'maggiorana q.b.'), monday, 'dinner');
  const lunch = await createRecipe(request, monday, LUNCH, 'aneto q.b.');
  await plan(request, monday, lunch, monday, 'lunch');
  await plan(request, monday, lunch, addDays(monday, 3), 'lunch');
  for (const key of ['marjoram', 'dill']) {
    const bought = await request.post(`/api/pantry/products?today=${monday}`, {
      data: { ingredient_id: key },
    });
    expect(bought.status()).toBe(201);
  }
}

test('@flow 👍 e un fresco finito dalla card; la card ignorata rende incerto il fresco', async ({
  page,
  request,
  specData,
  captureScreenshot,
}) => {
  const monday = specData.weeks[0]!;
  await setUp(request, monday);
  await setToday(page, addDays(monday, 1), '09:00'); // Tuesday: Monday's meals are done
  await openApp(page, '/');

  // Two cards, the dinner first; the chips are the fresh products of each meal.
  await expect(page.getByRole('region', { name: t('cards:section') })).toBeVisible();
  const dinner = card(page, DINNER);
  const lunch = card(page, LUNCH);
  await expect(dinner).toContainText(t('cards:question', { title: DINNER }));
  await expect(dinner).toContainText(t('cards:when.dinner_yesterday'));
  await expect(lunch).toBeVisible();
  await expect(page.locator('[data-card]').first()).toHaveAttribute('aria-label', t('cards:label', { title: DINNER }));
  // The answer is one tap, in view without scrolling.
  const liked = dinner.getByRole('button', { name: t('cards:verdict.liked') });
  await expect(liked).toBeInViewport();

  // 👍 in one tap, then "Maggiorana" finished.
  await liked.click();
  await expect(liked).toHaveAttribute('aria-pressed', 'true');
  const marjoram = dinner.getByRole('button', {
    name: 'Maggiorana',
    exact: true,
  });
  await marjoram.click();
  await expect(toast(page, t('cards:fresh.finished', { name: 'Maggiorana' }))).toBeVisible();
  await expect(marjoram).toHaveAttribute('aria-pressed', 'true');
  await captureScreenshot('cards');

  // Optional details: 4 stars.
  await dinner.getByRole('button', { name: t('cards:details.open') }).click();
  const details = page.getByRole('dialog', {
    name: t('cards:details.title', { title: DINNER }),
  });
  await details.getByRole('button', { name: t('cards:details.star_other', { count: 4 }) }).click();
  await captureScreenshot('cards-details');
  await details.getByRole('button', { name: t('cards:details.save') }).click();
  await expect(toast(page, t('cards:details.saved'))).toBeVisible();

  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(dinner).toBeVisible();
  await captureScreenshot('cards', { project: 'desktop' });
  await page.setViewportSize({ width: 390, height: 844 });

  // The pantry follows without a reload: marjoram finished (explicit answer), dill at home.
  await goTo(page, 'pantry');
  await expect(await freshRow(page, 'Maggiorana')).toContainText(t('pantry:state.finished'));
  await expect(await freshRow(page, 'Aneto')).toContainText(t('pantry:state.atHome'));
  // Fresh at home with a "q.b." need on Thursday: nothing to check yet.
  await goTo(page, 'shopping');
  await expect(checkRow(page, 'dill')).toHaveCount(0);

  // The recipe page counts the 👍 and the stars.
  await goTo(page, 'recipes');
  const result = page
    .getByRole('list', { name: t('recipes:list.results') })
    .getByRole('link')
    .filter({ hasText: DINNER });
  await navigateByLink(page, result, /\/recipes\/\d+$/);
  const history = page.getByRole('region', {
    name: t('recipes:detail.history'),
  });
  await expect(history).toContainText(t('recipes:detail.liked', { count: 1 }));
  await expect(history).toContainText(t('recipes:detail.stars_one', { count: 1, avg: '4' }));

  // Wednesday: two days after the meals the cards are gone; the ignored lunch card made
  // its dill "da controllare" (incerto), never "finito"; nothing was asked.
  await advanceDays(page, 1);
  await goTo(page, 'today');
  await expect(page.getByRole('heading', { level: 1, name: t('common:nav.today') })).toBeVisible();
  await expect(page.locator('[data-card]')).toHaveCount(0);
  await goTo(page, 'pantry');
  const dill = await freshRow(page, 'Aneto');
  await expect(dill).toContainText(t('pantry:state.uncertain'));
  await expect(dill).not.toContainText(t('pantry:state.finished'));
  await expect(await freshRow(page, 'Maggiorana')).toContainText(t('pantry:state.finished'));
  // …and the uncertain dill is in "Controlla prima di uscire" (acceptance step 8).
  await goTo(page, 'shopping');
  await expect(checkRow(page, 'dill')).toBeVisible();
  await expectNoReload(page);
});
