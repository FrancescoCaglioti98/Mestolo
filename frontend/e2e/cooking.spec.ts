/**
 * Cooking mode (T52, PIANO.md §4.10) on the phone, against the real backend, with the
 * browser clock (`page.clock`) for "today" and for the timers.
 *
 * Acceptance step 10 (PIANO.md §6): from the recipe page (client-side navigation) "Cucina
 * ora" opens today's dinner of the plan; the servings go from 2 to 4 (quantities scaled),
 * the steps go one at a time and by section, a timer from the text rings, "Fine" shows the
 * final card (the same as the home's): 👍 and a fresh product finished, all optional.
 * Then: the timers survive a reload; a "Cucina ora" outside the plan, abandoned, writes
 * nothing, and finished lowers the pantry by the dose cooked (never more than the margin).
 */
import type { APIRequestContext, Page } from '@playwright/test';

import { setToday } from './support/clock';
import { addDays } from './support/data-registry';
import { t } from './support/i18n';
import { expectNoReload, navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';
import { toast } from './support/toast';

const PLANNED = 'E2E T52 Couscous ai porcini';
const EGGS = 'E2E T52 Uova sode';
const OFF_PLAN = 'E2E T52 Tabbouleh di bulgur';

const MINUTE = 60_000;

async function createRecipe(
  request: APIRequestContext,
  today: string,
  title: string,
  ingredients: string,
  steps: string,
): Promise<number> {
  const recipe = await request.post(`/api/recipes?today=${today}`, {
    data: { title, category: 'other', servings: 2, ingredients_text: ingredients, steps_text: steps },
  });
  expect(recipe.status()).toBe(201);
  return ((await recipe.json()) as { id: number }).id;
}

async function dinnerSlot(request: APIRequestContext, monday: string) {
  const week = await request.get(`/api/plan?today=${monday}&week=${monday}`);
  const { slots } = (await week.json()) as {
    slots: { id: number; date: string; meal: string; servings: number; done: boolean }[];
  };
  return slots.find((slot) => slot.date === monday && slot.meal === 'dinner')!;
}

async function goTo(page: Page, section: 'pantry' | 'recipes'): Promise<void> {
  await navigateByLink(page, page.getByRole('link', { name: t(`common:nav.${section}`), exact: true }), `/${section}`);
}

async function openRecipe(page: Page, title: string): Promise<void> {
  await goTo(page, 'recipes');
  const result = page.getByRole('list', { name: t('recipes:list.results') }).getByRole('link').filter({ hasText: title });
  await navigateByLink(page, result, /\/recipes\/\d+$/);
}

async function cookNow(page: Page): Promise<void> {
  await navigateByLink(page, page.getByRole('link', { name: t('recipes:detail.cookNow') }), /\/cook\/\d+$/);
}

async function productRow(page: Page, tab: 'fresh' | 'long_life', name: string) {
  await page.getByRole('tab', { name: new RegExp(`^${t(`pantry:tabs.${tab}`)}`) }).click();
  return page
    .getByRole('list', { name: t('pantry:list.label', { tab: t(`pantry:tabs.${tab}`) }) })
    .getByRole('button')
    .filter({ hasText: name });
}

function stepText(page: Page) {
  return page.getByTestId('cooking-step-text');
}

function timers(page: Page) {
  return page.getByRole('region', { name: t('cooking:timers.label') });
}

test('@flow modalità cottura con porzioni cambiate → card finale (passo 10)', async ({
  page,
  request,
  specData,
  captureScreenshot,
}) => {
  const monday = specData.weeks[0]!;
  const id = await createRecipe(
    request,
    monday,
    PLANNED,
    '160 g di couscous\nfunghi porcini q.b.',
    [
      '## Funghi',
      'Pulite i funghi porcini e tagliateli a fette.',
      'Cuocete i funghi in padella per 10 minuti a fuoco vivace.',
      '## Couscous',
      "Versate il couscous nell'acqua bollente e lasciate riposare 5 minuti.",
      'Sgranate il couscous con una forchetta e unite i funghi.',
    ].join('\n'),
  );
  const slot = await dinnerSlot(request, monday);
  const planned = await request.patch(`/api/plan/slots/${slot.id}?today=${monday}`, {
    data: { recipe_id: id, people: 2, servings: 2, skipped: false },
  });
  expect(planned.status()).toBe(200);
  const bought = await request.post(`/api/pantry/products?today=${monday}`, { data: { ingredient_id: 'porcini' } });
  expect(bought.status()).toBe(201);

  await setToday(page, monday, '19:00');
  await openApp(page, '/');
  await openRecipe(page, PLANNED);
  await cookNow(page);

  // Today's dinner, with its servings; nothing is saved yet.
  await expect(page.getByText(t('cooking:planMeal.dinner'))).toBeVisible();
  await expect(page.getByText(t('common:servings.count_other', { count: 2 }))).toBeVisible();
  // A guest more: 4 servings, the quantities follow.
  await page.getByRole('button', { name: t('common:servings.increase') }).click();
  await page.getByRole('button', { name: t('common:servings.increase') }).click();
  await expect(page.getByText(t('common:servings.count_other', { count: 4 }))).toBeVisible();

  // One step at a time, by section.
  await expect(page.getByText(t('cooking:section', { section: 'Funghi', current: 1, count: 2 }))).toBeVisible();
  await expect(page.getByText(t('cooking:progress', { current: 1, total: 4 }))).toBeVisible();
  await expect(stepText(page)).toHaveText('Pulite i funghi porcini e tagliateli a fette.');
  const next = page.getByRole('button', { name: t('cooking:next') });
  await expect(next).toBeInViewport();
  await next.click();

  // The timer of the step: it rings when its time has passed.
  await expect(stepText(page)).toContainText('per 10 minuti');
  await page.getByRole('button', { name: t('cooking:timers.startLabel', { duration: '10 minuti' }) }).click();
  await expect(timers(page).getByRole('timer')).toHaveText(/^(10:00|9:5\d)$/);
  await captureScreenshot('cooking');
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(stepText(page)).toBeVisible();
  await captureScreenshot('cooking', { project: 'desktop' });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.clock.fastForward(10 * MINUTE);
  await expect(timers(page).getByRole('timer')).toHaveText(t('cooking:timers.done'));
  await page.getByRole('button', { name: t('cooking:timers.remove', { step: 2 }) }).click();
  await expect(timers(page)).toHaveCount(0);

  // The ingredients of the step, scaled to 4 servings (160 g for 2 → 320 g).
  await next.click();
  await expect(page.getByText(t('cooking:section', { section: 'Couscous', current: 1, count: 2 }))).toBeVisible();
  await expect(page.getByRole('region', { name: t('cooking:ingredients.inStep') })).toContainText('320 g');

  // All the steps, by section; a tap goes back to one step.
  await page.getByRole('button', { name: t('cooking:view.list') }).click();
  await expect(page.getByRole('heading', { name: 'Funghi', exact: true })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Couscous', exact: true })).toBeVisible();
  await captureScreenshot('cooking-list');
  await page.getByRole('button', { name: t('cooking:goToStep', { number: 4 }) }).click();
  await expect(stepText(page)).toContainText('Sgranate il couscous');

  // "Fine" on the last step: the meal is cooked, the final card is the home's card.
  const finish = page.getByRole('button', { name: t('cooking:finish') });
  await expect(finish).toBeInViewport();
  await finish.click();
  await expect(page).toHaveURL(new RegExp(`/cook/${id}/done\\?slot=${slot.id}$`));
  const card = page.getByRole('group', { name: t('cards:label', { title: PLANNED }) });
  await expect(card).toContainText(t('cards:when.dinner_today'));
  const liked = card.getByRole('button', { name: t('cards:verdict.liked') });
  await expect(liked).toBeInViewport();
  await liked.click();
  await expect(liked).toHaveAttribute('aria-pressed', 'true');
  const porcini = card.getByRole('button', { name: 'Funghi porcini', exact: true });
  await porcini.click();
  await expect(toast(page, t('cards:fresh.finished', { name: 'Funghi porcini' }))).toBeVisible();
  await captureScreenshot('cooking-done');
  await page.setViewportSize({ width: 1440, height: 900 });
  await expect(card).toBeVisible();
  await captureScreenshot('cooking-done', { project: 'desktop' });
  await page.setViewportSize({ width: 390, height: 844 });

  // "Chiudi": back to the recipe, which counts the meal and the 👍 without a reload.
  await navigateByLink(page, page.getByRole('link', { name: t('cooking:done.close') }), `/recipes/${id}`);
  const history = page.getByRole('region', { name: t('recipes:detail.history') });
  await expect(history).toContainText(t('recipes:detail.timesCooked_one', { count: 1 }));
  await expect(history).toContainText(t('recipes:detail.liked', { count: 1 }));
  await goTo(page, 'pantry');
  await expect(await productRow(page, 'fresh', 'Funghi porcini')).toContainText(t('pantry:state.finished'));
  await expectNoReload(page);

  // The dinner is done today, with the servings cooked (PIANO.md §0 D13).
  const after = await dinnerSlot(request, monday);
  expect([after.done, after.servings]).toEqual([true, 4]);
});

test('@flow i timer della cottura sopravvivono a un ricaricamento', async ({ page, request, specData }) => {
  const today = addDays(specData.weeks[1]!, 2);
  const id = await createRecipe(
    request,
    today,
    EGGS,
    '',
    'Cuocete in acqua bollente per 9 minuti.\nRaffreddate sotto acqua fredda per 2 minuti.',
  );
  await setToday(page, today, '08:00');
  await openApp(page, `/cook/${id}`);

  await page.getByRole('button', { name: t('cooking:timers.startLabel', { duration: '9 minuti' }) }).click();
  await page.getByRole('button', { name: t('cooking:next') }).click();
  await page.getByRole('button', { name: t('cooking:timers.startLabel', { duration: '2 minuti' }) }).click();
  await expect(timers(page).getByRole('timer')).toHaveCount(2);
  await page.clock.fastForward(3 * MINUTE);
  await expect(timers(page).getByRole('timer')).toHaveText([t('cooking:timers.done'), /^(6:00|5:5\d)$/]);

  // A reload (or the phone closing the tab): the timers go on where they were.
  await page.reload();
  await expect(stepText(page)).toContainText('Raffreddate');
  const timer = timers(page).getByRole('listitem');
  await expect(timer).toHaveCount(2);
  await expect(timer.nth(1)).toContainText(t('cooking:timers.item', { step: 1, duration: '9 minuti' }));
  await expect(timer.nth(1).getByRole('timer')).toHaveText(/^(6:00|5:5\d)$/);
  await page.clock.fastForward(6 * MINUTE);
  await expect(timer.nth(1).getByRole('timer')).toHaveText(t('cooking:timers.done'));

  // Nothing was saved: the recipe was never cooked.
  const recipe = await request.get(`/api/recipes/${id}?today=${today}`);
  expect(((await recipe.json()) as { times_cooked: number }).times_cooked).toBe(0);
});

test('@flow "Cucina ora" fuori piano: abbandonata non scrive nulla, finita scala la dispensa', async ({
  page,
  request,
  specData,
}) => {
  const today = specData.weeks[2]!;
  await createRecipe(
    request,
    today,
    OFF_PLAN,
    '200 g di bulgur\nsalvia q.b.',
    'Ammollate il bulgur in acqua calda per 20 minuti.\nUnite la salvia tritata.',
  );
  const set = await request.post(`/api/pantry/product/events?today=${today}&key=bulgur`, {
    data: { type: 'manual_set', quantity: { amount: 500, unit: 'g' } },
  });
  expect(set.status()).toBe(201);

  await setToday(page, today, '13:00');
  await openApp(page, '/');
  await goTo(page, 'pantry');
  const before = await productRow(page, 'long_life', 'Bulgur');
  await expect(before).toContainText('500 g');

  // Opened and left before "Fine": no meal of the plan, nothing written.
  await openRecipe(page, OFF_PLAN);
  await cookNow(page);
  await expect(page.getByText(t('cooking:planMeal.lunch'))).toHaveCount(0);
  await page.getByRole('button', { name: t('cooking:next') }).click();
  await navigateByLink(page, page.getByRole('link', { name: t('cooking:exit') }), /\/recipes\/\d+$/);
  await expect(page.getByRole('region', { name: t('recipes:detail.history') })).toContainText(
    t('recipes:detail.neverCooked'),
  );
  await goTo(page, 'pantry');
  await expect(await productRow(page, 'long_life', 'Bulgur')).toContainText('500 g');

  // Cooked to the end for 2: the final card (outside the plan), ignorable.
  await openRecipe(page, OFF_PLAN);
  await cookNow(page);
  await page.getByRole('button', { name: t('cooking:next') }).click();
  await page.getByRole('button', { name: t('cooking:finish') }).click();
  await expect(page).toHaveURL(/\/cook\/\d+\/done\?session=\d+$/);
  const card = page.getByRole('group', { name: t('cards:label', { title: OFF_PLAN }) });
  await expect(card).toContainText(t('cards:when.cooked_today'));
  await navigateByLink(page, page.getByRole('link', { name: t('cooking:done.close') }), /\/recipes\/\d+$/);

  // The recipe counts it; the pantry used the dose cooked: 500 − 200 × 1.15 (the margin).
  await expect(page.getByRole('region', { name: t('recipes:detail.history') })).toContainText(
    t('recipes:detail.timesCooked_one', { count: 1 }),
  );
  await goTo(page, 'pantry');
  await expect(await productRow(page, 'long_life', 'Bulgur')).toContainText(t('pantry:about', { quantity: '270 g' }));
  await expectNoReload(page);
});
