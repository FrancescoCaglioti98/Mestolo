/**
 * Home "Oggi" (T51, PIANO.md §4.9) against the real backend, with the browser clock
 * (`page.clock`) and client-side navigation only after the first load.
 *
 * Wednesday 2028-06-07 (set up through the API on Monday):
 * - lunch "Porridge" (oats, semolina, honey: 100 g bought of each, the recipe needs more)
 *   and dinner "Vellutata di zucca" → section 1 with "Cucina ora";
 * - Tuesday's dinner (chives "q.b.", bought on Monday) → its card (section 2, T50);
 * - three products needed today with too little at home → **only 2 questions**; one
 *   answered with one tap does not bring a third one (acceptance: never more than 2);
 * - stracchino expiring on Thursday → section 4; "Proponimi qualcosa che li usa" opens
 *   the plan of the week without writing anything (acceptance step 11, the home part);
 * - cinnamon confirmed as a stock → the stock row; "aggiungi alla spesa" puts it in the
 *   list (it stays in the pantry, "sta finendo").
 * The cache rule (PIANO.md §6): the dinner marked "saltato" in the plan disappears from
 * the home reached with the link of the bar. The first launch (a day before any data of
 * the shared database) shows no empty section and no question.
 *
 * The pantry is shared by all the specs: the assertions look only at this spec's items
 * (the stock row may contain the stocks of other specs).
 */
import type { APIRequestContext, Page, Request } from '@playwright/test';

import { advanceDays, setToday } from './support/clock';
import { addDays } from './support/data-registry';
import { t } from './support/i18n';
import { expectNoReload, navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';
import { toast } from './support/toast';

const LUNCH = 'E2E T51 Porridge del mercoledì';
const DINNER = 'E2E T51 Vellutata di zucca';
const YESTERDAY = 'E2E T51 Frittata del martedì';
const NEEDED = ['honey', 'oats', 'semolina'] as const;

async function goTo(page: Page, section: 'today' | 'plan' | 'shopping' | 'pantry'): Promise<void> {
  const link = page.getByRole('link', { name: t(`common:nav.${section}`), exact: true });
  await navigateByLink(page, link, section === 'today' ? '/' : `/${section}`);
}

async function createRecipe(request: APIRequestContext, monday: string, title: string, lines: string) {
  const recipe = await request.post(`/api/recipes?today=${monday}`, {
    data: { title, category: 'other', servings: 2, ingredients_text: lines },
  });
  expect(recipe.status()).toBe(201);
  return ((await recipe.json()) as { id: number }).id;
}

async function plan(request: APIRequestContext, monday: string, recipeId: number, date: string, meal: string) {
  const week = await request.get(`/api/plan?today=${monday}&week=${monday}`);
  const { slots } = (await week.json()) as { slots: { id: number; date: string; meal: string }[] };
  const slot = slots.find((s) => s.date === date && s.meal === meal)!.id;
  const patched = await request.patch(`/api/plan/slots/${slot}?today=${monday}`, {
    data: { recipe_id: recipeId, people: 2, servings: 2, skipped: false },
  });
  expect(patched.status()).toBe(200);
}

async function setUp(request: APIRequestContext, monday: string): Promise<void> {
  const wednesday = addDays(monday, 2);
  const lunch = await createRecipe(request, monday, LUNCH, '300 g di avena\n300 g di semola\n200 g di miele');
  await plan(request, monday, lunch, wednesday, 'lunch');
  await plan(request, monday, await createRecipe(request, monday, DINNER, '500 g di zucca'), wednesday, 'dinner');
  const tuesday = await createRecipe(request, monday, YESTERDAY, 'erba cipollina q.b.');
  await plan(request, monday, tuesday, addDays(monday, 1), 'dinner');
  const purchases = [
    ...NEEDED.map((key) => ({ ingredient_id: key, quantity: { amount: 100, unit: 'g' } })),
    { ingredient_id: 'chives' },
    { ingredient_id: 'stracchino', expires_on: addDays(monday, 3) },
  ];
  for (const data of purchases) {
    const bought = await request.post(`/api/pantry/products?today=${monday}`, { data });
    expect(bought.status()).toBe(201);
  }
  const stock = await request.post(`/api/pantry/stock-proposal/confirm?today=${monday}`, {
    data: { ingredient_id: 'cinnamon' },
  });
  expect(stock.status()).toBe(201);
}

function section(page: Page, name: string) {
  return page.getByRole('region', { name });
}

test('@flow la home di mercoledì: pasti, card, al massimo 2 domande, scadenze e scorte', async ({
  page,
  request,
  specData,
  captureScreenshot,
}) => {
  const monday = specData.weeks[1]!;
  const wednesday = addDays(monday, 2);
  await setUp(request, monday);
  await setToday(page, wednesday, '09:00');
  await openApp(page, '/');

  // The five sections in the order of §4.9 (the stocks are one collapsed row).
  await expect(section(page, t('today:meals.title'))).toBeVisible();
  const headings = page.getByRole('main').getByRole('heading', { level: 2 });
  await expect(headings).toHaveText([
    t('today:meals.title'),
    t('cards:section'),
    t('today:questions.title'),
    t('today:expiring.title'),
  ]);
  const stockRow = page.getByRole('button', { name: /^Scorte · \d+$/ });
  await expect(stockRow).toHaveAttribute('aria-expanded', 'false');

  // 1. Lunch then dinner, each with "Cucina ora" for its own meal.
  const meals = section(page, t('today:meals.title')).getByRole('listitem');
  await expect(meals).toHaveCount(2);
  await expect(meals.nth(0)).toContainText(LUNCH);
  await expect(meals.nth(1)).toContainText(DINNER);
  const cook = page.getByRole('link', { name: t('today:meals.cookLabel', { title: LUNCH }) });
  await expect(cook).toHaveAttribute('href', /^\/cook\/\d+\?slot=\d+$/);
  // 2. Yesterday's card, answered in one tap.
  const card = page.getByRole('group', { name: t('cards:label', { title: YESTERDAY }) });
  await expect(card).toBeVisible();
  // The main actions are in view without scrolling (390×844).
  await expect(cook).toBeInViewport();
  await expect(card.getByRole('button', { name: t('cards:verdict.liked') })).toBeInViewport();

  // 3. Three candidates, never more than 2 questions (the first two by key).
  const questions = page.locator('[data-question]');
  await expect(questions).toHaveCount(2);
  await expect(questions.nth(0)).toHaveAttribute('data-question', NEEDED[0]);
  await expect(questions.nth(1)).toHaveAttribute('data-question', NEEDED[1]);
  await expect(page.locator('[data-question="semolina"]')).toHaveCount(0);
  await captureScreenshot('home');

  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(section(page, t('today:meals.title'))).toBeVisible();
  await captureScreenshot('home', { project: 'desktop' });
  await page.setViewportSize({ width: 390, height: 844 });

  // "Abbastanza" in one tap: the answered question takes one of the two places.
  const honey = page.getByRole('group', { name: t('today:questions.label', { name: 'Miele' }) });
  await honey.getByRole('button', { name: t('today:questions.answer.enough') }).click();
  await expect(toast(page, t('today:questions.done.enough', { name: 'Miele' }))).toBeVisible();
  await expect(questions).toHaveCount(1);
  await expect(questions.first()).toHaveAttribute('data-question', 'oats');

  // 4. Stracchino expires tomorrow; "Proponimi qualcosa che li usa" only opens the plan.
  const expiring = page.locator('[data-expiring="stracchino"]');
  await expect(expiring).toContainText(t('today:expiring.when_tomorrow'));
  const writes: string[] = [];
  const onRequest = (req: Request) => {
    if (req.method() !== 'GET') writes.push(`${req.method()} ${req.url()}`);
  };
  page.on('request', onRequest);
  await navigateByLink(page, page.getByRole('link', { name: t('today:expiring.propose') }), '/plan');
  await expect(page.locator(`[data-slot="${wednesday}:dinner"]`)).toContainText(DINNER);
  page.off('request', onRequest);
  expect(writes).toEqual([]);
  const wishes = await request.get(`/api/wishes?today=${wednesday}&week=${monday}`);
  const fromPantry = ((await wishes.json()) as { from_pantry: { key: string }[] }).from_pantry;
  expect(fromPantry.map((item) => item.key)).toContain('stracchino');

  // The cache rule: the dinner skipped in the plan leaves the home reached by the bar.
  const dinner = page.locator(`[data-slot="${wednesday}:dinner"]`);
  await dinner.getByRole('button', { name: new RegExp(`^${t('plan:skip.mark')}:`) }).click();
  await expect(dinner.getByText(t('plan:skip.skipped'), { exact: true })).toBeVisible();
  await goTo(page, 'today');
  await expect(meals).toHaveCount(1);
  await expect(meals.first()).toContainText(LUNCH);

  // 5. The stock row opens; "aggiungi alla spesa" → in the list, still in the pantry.
  await stockRow.click();
  await expect(stockRow).toHaveAttribute('aria-expanded', 'true');
  const cinnamon = page.locator('[data-stock="cinnamon"]');
  await cinnamon.getByRole('button', { name: t('today:stock.addLabel', { name: 'Cannella' }) }).click();
  await expect(toast(page, t('today:stock.added', { name: 'Cannella' }))).toBeVisible();
  await expect(cinnamon).toContainText(t('today:stock.inList'));
  await captureScreenshot('home-stock');
  await goTo(page, 'shopping');
  await expect(page.locator('[data-item="cinnamon"]').first()).toBeVisible();
  await goTo(page, 'pantry');
  await page.getByRole('tab', { name: new RegExp(`^${t('pantry:tabs.stock')}`) }).click();
  await expect(page.getByRole('button').filter({ hasText: 'Cannella' }).first()).toBeVisible();

  // Thursday: the places of the day are free again, still never more than 2 questions.
  await advanceDays(page, 1);
  await goTo(page, 'today');
  await expect(page.getByRole('group', { name: t('cards:label', { title: LUNCH }) })).toBeVisible();
  expect(await questions.count()).toBeLessThanOrEqual(2);
  await expect(page.locator('[data-expiring="stracchino"]')).toContainText(t('today:expiring.when_today'));
  await expectNoReload(page);
});

test('@flow al primo avvio la home non mostra sezioni vuote né domande', async ({
  page,
  specData,
  captureScreenshot,
}) => {
  // A day before any data of the shared database: like a brand new instance.
  await setToday(page, addDays(specData.weeks[0]!, 2));
  await openApp(page, '/');
  await expect(page.getByRole('heading', { level: 2, name: t('today:empty.title') })).toBeVisible();
  await expect(page.getByRole('main').getByRole('heading', { level: 2 })).toHaveCount(1);
  await expect(page.locator('[data-question]')).toHaveCount(0);
  await expect(page.getByRole('region', { name: t('today:stock.title') })).toHaveCount(0);
  await captureScreenshot('home-empty');
  await navigateByLink(page, page.getByRole('link', { name: t('today:empty.plan') }), '/plan');
});
