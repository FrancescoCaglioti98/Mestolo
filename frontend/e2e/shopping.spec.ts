/**
 * Shopping list (T41) against the real backend — steps 5, 6 and 7 of the acceptance test
 * (PIANO.md §6) and the cache rule plan → shopping → pantry, always with client-side
 * navigation (a mutation that forgot `invalidateKitchen` would show stale data):
 *
 * - step 5: a recipe added to the plan ("Aggiungi al piano") fills the list by itself,
 *   with indicative quantities; a tap shows what an item is for; a manual item; an item
 *   moved to another aisle stays there; the recipe removed from the plan ("Togli dal
 *   piano") takes its items away;
 * - step 6: "Controlla prima di uscire": "ce l'ho" removes an item, "da comprare" moves
 *   it, an item without an answer is among those "Ho fatto la spesa" proposes;
 * - step 7: a tick with the prefilled quantity → the pantry shows the estimate (and the
 *   quantity changed from the cart); "annulla"; "Ho fatto la spesa" (D1) with an item
 *   not found left out: nothing becomes "finito".
 *
 * The list is global: other specs' staples can be in "Controlla" too, so the tests look
 * only at their own items (products and names in data-registry.ts).
 */
import type { APIRequestContext, Locator, Page } from '@playwright/test';

import { addDays } from './support/data-registry';
import { setToday } from './support/clock';
import { t } from './support/i18n';
import { expectNoReload, navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';
import { toast } from './support/toast';

const EGGPLANT_RECIPE = 'E2E T41 Melanzane ripiene';
const SOUP_RECIPE = 'E2E T41 Zuppa di legumi';
const PEPPER_RECIPE = 'E2E T41 Peperonata';
const HERBS = 'E2E T41 erbette di campo';
const SOAP = 'E2E T41 detersivo';

type Section = 'shopping' | 'plan' | 'recipes' | 'pantry';
const PATHS: Record<Section, string> = {
  shopping: '/shopping',
  plan: '/plan',
  recipes: '/recipes',
  pantry: '/pantry',
};

async function goTo(page: Page, section: Section): Promise<void> {
  await navigateByLink(page, page.getByRole('link', { name: t(`common:nav.${section}`), exact: true }), PATHS[section]);
}

function aisleList(page: Page, aisle: string): Locator {
  return page.getByRole('list', { name: t('shopping:toBuy.label', { aisle: t(`shopping:aisles.${aisle}`) }) });
}

function checkList(page: Page): Locator {
  return page.getByRole('list', { name: t('shopping:check.label') });
}

function cartList(page: Page): Locator {
  return page.getByRole('list', { name: t('shopping:cart.label') });
}

/** Close the visible toasts before a screenshot (they cover the list). */
async function dismissToasts(page: Page): Promise<void> {
  const region = page.getByRole('region', { name: t('common:toast.viewport').replace('{hotkey}', 'F8') });
  const close = region.getByRole('button', { name: t('common:actions.close') });
  while ((await close.count()) > 0) await close.first().click();
}

function row(list: Locator, key: string): Locator {
  return list.locator(`[data-item="${key}"]`);
}

async function createRecipe(request: APIRequestContext, today: string, title: string, ingredients: string) {
  const response = await request.post(`/api/recipes?today=${today}`, {
    // One serving: "Aggiungi al piano" plans the household size (1), so the doses stay as written.
    data: { title, category: 'other', servings: 1, ingredients_text: ingredients },
  });
  expect(response.status()).toBe(201);
  return ((await response.json()) as { id: number }).id;
}

async function planDinner(request: APIRequestContext, monday: string, day: string, recipeId: number) {
  const plan = await request.get(`/api/plan?today=${monday}&week=${monday}`);
  const { slots } = (await plan.json()) as { slots: { id: number; date: string; meal: string }[] };
  const dinner = slots.find((slot) => slot.date === day && slot.meal === 'dinner')!.id;
  const response = await request.patch(`/api/plan/slots/${dinner}?today=${monday}`, {
    data: { recipe_id: recipeId, people: 1, servings: 1 },
  });
  expect(response.status()).toBe(200);
}

/** "Aggiungi al piano" from the recipe page (reached with the navigation of the app). */
async function addToPlanFromRecipe(page: Page, title: string, recipeId: number, dayIndex: number) {
  await goTo(page, 'recipes');
  await page.getByRole('searchbox', { name: t('recipes:search.label') }).fill(title);
  await navigateByLink(
    page,
    page.getByRole('list', { name: t('recipes:list.results') }).getByRole('link').filter({ hasText: title }),
    `/recipes/${recipeId}`,
  );
  await page.getByRole('group', { name: t('recipes:detail.actions') }).getByRole('button', { name: t('plan:add.open') }).click();
  const sheet = page.getByRole('dialog', { name: t('plan:add.title') });
  await sheet.getByRole('region').nth(dayIndex).getByRole('button', { name: new RegExp(t('plan:meal.dinner')) }).click();
  await expect(sheet).toBeHidden();
}

test.describe('Spesa', () => {
  test('@flow aggiungi una ricetta al piano → la lista si aggiorna da sola; toglila → le sue voci spariscono', async ({
    page,
    request,
    specData,
    captureScreenshot,
  }) => {
    test.setTimeout(90_000);
    const monday = specData.weeks[0]!;
    const tuesday = addDays(monday, 1);
    const recipeId = await createRecipe(
      request,
      monday,
      EGGPLANT_RECIPE,
      `600 g di melanzane\n200 g di lenticchie\n${HERBS} q.b.`,
    );
    await setToday(page, monday);
    await openApp(page, '/');
    await goTo(page, 'shopping');
    await expect(page.getByRole('heading', { level: 1, name: t('shopping:title') })).toBeVisible();
    await expect(page.locator('[data-item="eggplant"]')).toHaveCount(0);

    // Plan → shopping: the list follows the plan by itself (no "genera").
    await addToPlanFromRecipe(page, EGGPLANT_RECIPE, recipeId, 1);
    await goTo(page, 'shopping');
    const eggplant = row(aisleList(page, 'produce'), 'eggplant');
    await expect(eggplant).toContainText('Melanzana');
    await expect(eggplant).toContainText(t('quantity:about', { quantity: '600 g' }));
    await expect(row(checkList(page), 'lentils')).toContainText(t('shopping:check.needed', { quantity: 'circa 200 g' }));
    await expect(row(aisleList(page, 'other'), 'e2e t41 erbette di campo')).toContainText(HERBS);

    // A tap shows what it is for; nothing more until then.
    await expect(eggplant.getByText(t('shopping:uses.title'))).toHaveCount(0);
    await eggplant.getByRole('button', { name: t('shopping:item.details', { name: 'Melanzana' }) }).click();
    await expect(eggplant).toContainText(`${EGGPLANT_RECIPE} (${shortDay(tuesday)} · cena) 600 g`);

    // A manual item, always available on top.
    await page.getByRole('textbox', { name: t('shopping:add.label') }).fill(SOAP);
    await page.getByRole('button', { name: t('shopping:add.submit'), exact: true }).click();
    await expect(row(aisleList(page, 'other'), 'e2e t41 detersivo')).toContainText(SOAP);

    // Moved to another aisle: remembered.
    await eggplant.getByRole('button', { name: t('shopping:move.action') }).click();
    const move = page.getByRole('dialog', { name: t('shopping:move.title', { name: 'Melanzana' }) });
    await move.getByRole('button', { name: t('shopping:aisles.frozen') }).click();
    await expect(move).toBeHidden();
    await expect(row(aisleList(page, 'frozen'), 'eggplant')).toBeVisible();
    await dismissToasts(page);
    await captureScreenshot('shopping-list');
    await page.setViewportSize({ width: 1440, height: 900 });
    await captureScreenshot('shopping-list', { project: 'desktop' });
    await page.setViewportSize({ width: 390, height: 844 });
    // The main actions are in view without scrolling (390×844).
    await expect(page.getByRole('button', { name: t('shopping:bulk.open') })).toBeInViewport();
    await expect(page.getByRole('textbox', { name: t('shopping:add.label') })).toBeInViewport();
    await expect(checkList(page)).toBeInViewport();

    // Plan → shopping again: "Togli dal piano" takes its items away; the manual one stays.
    await goTo(page, 'plan');
    await page.locator(`[data-slot="${tuesday}:dinner"]`).locator('button[aria-haspopup="dialog"]').click();
    await page.getByRole('dialog').getByRole('button', { name: t('plan:sheet.clear') }).click();
    await goTo(page, 'shopping');
    await expect(row(aisleList(page, 'other'), 'e2e t41 detersivo')).toBeVisible();
    for (const key of ['eggplant', 'lentils', 'e2e t41 erbette di campo']) {
      await expect(page.locator(`[data-item="${key}"]`)).toHaveCount(0);
    }
    await expectNoReload(page);

    // The manual item is removed from the list (it was only for this test).
    await row(aisleList(page, 'other'), 'e2e t41 detersivo')
      .getByRole('button', { name: t('shopping:item.details', { name: SOAP }) })
      .click();
    await page.getByRole('button', { name: t('shopping:removeManual') }).click();
    await expect(page.locator('[data-item="e2e t41 detersivo"]')).toHaveCount(0);
  });

  test('@flow Controlla prima di uscire: ce l\'ho, da comprare, senza risposta', async ({
    page,
    request,
    specData,
    captureScreenshot,
  }) => {
    const monday = specData.weeks[1]!;
    const recipeId = await createRecipe(
      request,
      monday,
      SOUP_RECIPE,
      '200 g di ceci\n200 g di fagioli\n100 g di farro',
    );
    await planDinner(request, monday, addDays(monday, 2), recipeId);
    await setToday(page, monday);
    await openApp(page, '/');
    await goTo(page, 'shopping');

    // Long-life products never seen by the pantry: "Controlla" (D3), on top.
    const check = checkList(page);
    for (const key of ['chickpeas', 'beans', 'spelt']) await expect(row(check, key)).toBeVisible();
    await captureScreenshot('shopping-check');

    await row(check, 'chickpeas').getByRole('button', { name: t('shopping:check.have') }).click();
    await expect(page.locator('[data-item="chickpeas"]')).toHaveCount(0);
    await row(check, 'beans').getByRole('button', { name: t('shopping:check.toBuy') }).click();
    await expect(row(aisleList(page, 'pantry'), 'beans')).toBeVisible();
    await expect(row(check, 'beans')).toHaveCount(0);

    // No answer: still in "Controlla", and "Ho fatto la spesa" proposes it, selected.
    await expect(row(check, 'spelt')).toBeVisible();
    await page.getByRole('button', { name: t('shopping:bulk.open') }).click();
    const sheet = page.getByRole('dialog', { name: t('shopping:bulk.title') });
    await expect(sheet.getByRole('checkbox', { name: /Farro/ })).toHaveAttribute('aria-checked', 'true');
    await expect(sheet.getByRole('checkbox', { name: /Fagioli/ })).toHaveAttribute('aria-checked', 'true');
    await expect(sheet.getByRole('checkbox', { name: /Ceci/ })).toHaveCount(0);
    await page.keyboard.press('Escape');

    // The answers reached the pantry (cache: shopping → pantry, client-side).
    await goTo(page, 'pantry');
    await page.getByRole('tab', { name: new RegExp(`^${t('pantry:tabs.long_life')}`) }).click();
    const longLife = page.getByRole('list', { name: t('pantry:list.label', { tab: t('pantry:tabs.long_life') }) });
    await expect(longLife.getByRole('button').filter({ hasText: 'Ceci' })).toContainText(
      t('pantry:about', { quantity: '200 g' }),
    );
    await expectNoReload(page);
  });

  test('@flow spunta con quantità precompilata → la dispensa mostra la stima; "Ho fatto la spesa"', async ({
    page,
    request,
    specData,
    captureScreenshot,
  }) => {
    test.setTimeout(90_000);
    const monday = specData.weeks[2]!;
    const recipeId = await createRecipe(request, monday, PEPPER_RECIPE, '4 peperoni\n300 g di orzo\n2 carote');
    await setToday(page, monday);
    await openApp(page, '/');

    // Plan → shopping → pantry, never reloading the page.
    await addToPlanFromRecipe(page, PEPPER_RECIPE, recipeId, 2);
    await goTo(page, 'shopping');
    const barley = row(checkList(page), 'barley');
    await expect(barley).toBeVisible();
    await barley.getByRole('button', { name: t('shopping:check.toBuy') }).click();
    await expect(row(aisleList(page, 'pantry'), 'barley')).toBeVisible();

    // One tap: bought, with the prefilled quantity (one usual package of 500 g).
    await page.getByRole('button', { name: t('shopping:tick.action', { name: 'Orzo' }) }).click();
    await expect(toast(page, t('shopping:tick.done', { name: 'Orzo' }))).toBeVisible();
    const inCart = row(cartList(page), 'barley');
    await expect(inCart).toContainText('500 g');
    await goTo(page, 'pantry');
    await page.getByRole('tab', { name: new RegExp(`^${t('pantry:tabs.long_life')}`) }).click();
    const longLife = page.getByRole('list', { name: t('pantry:list.label', { tab: t('pantry:tabs.long_life') }) });
    await expect(longLife.getByRole('button').filter({ hasText: 'Orzo' })).toContainText(
      t('pantry:about', { quantity: '500 g' }),
    );

    // The arrow on the bought item changes the quantity: 2 packs = 1 kg.
    await goTo(page, 'shopping');
    await row(cartList(page), 'barley').getByRole('button', { name: t('shopping:cart.edit', { name: 'Orzo' }) }).click();
    const edit = page.getByRole('dialog', { name: `${t('shopping:purchase.title')} Orzo` });
    await edit.getByRole('textbox', { name: t('pantry:addSheet.amount') }).fill('2');
    await edit.getByRole('button', { name: t('pantry:units.pack') }).click();
    await edit.getByRole('button', { name: t('shopping:purchase.save') }).click();
    await expect(edit).toBeHidden();
    await expect(row(cartList(page), 'barley')).toContainText('1 kg');
    await goTo(page, 'pantry');
    await page.getByRole('tab', { name: new RegExp(`^${t('pantry:tabs.long_life')}`) }).click();
    await expect(longLife.getByRole('button').filter({ hasText: 'Orzo' })).toContainText(
      t('pantry:about', { quantity: '1 kg' }),
    );

    // A tick and its "annulla": the item is back.
    await goTo(page, 'shopping');
    await page.getByRole('button', { name: t('shopping:tick.action', { name: 'Carota' }) }).click();
    await row(cartList(page), 'carrot').getByRole('button', { name: t('shopping:cart.undoItem', { name: 'Carota' }) }).click();
    await expect(row(aisleList(page, 'produce'), 'carrot')).toBeVisible();

    // "Ho fatto la spesa" (D1): everything still to buy, selected; the carrots were not
    // found. Other specs' staples (the list is global) are left out too.
    await dismissToasts(page);
    await page.getByRole('button', { name: t('shopping:bulk.open') }).click();
    const sheet = page.getByRole('dialog', { name: t('shopping:bulk.title') });
    const boxes = sheet.getByRole('checkbox');
    await expect(sheet.getByRole('checkbox', { name: /Peperone/ })).toHaveAttribute('aria-checked', 'true');
    for (const box of await boxes.all()) {
      const name = (await box.textContent()) ?? '';
      if (!name.includes('Peperone')) await box.click();
    }
    await expect(sheet.getByRole('checkbox', { name: /Carota/ })).toHaveAttribute('aria-checked', 'false');
    await captureScreenshot('shopping-bulk');
    await sheet.getByRole('button', { name: t('shopping:bulk.confirm', { count: 1 }) }).click();
    await expect(sheet).toBeHidden();
    await expect(row(cartList(page), 'bell_pepper')).toContainText('4');
    await expect(row(aisleList(page, 'produce'), 'carrot')).toBeVisible();

    // The pantry has the peppers; the carrots left out are not "finite" (never seen).
    await goTo(page, 'pantry');
    const fresh = page.getByRole('list', { name: t('pantry:list.label', { tab: t('pantry:tabs.fresh') }) });
    await expect(fresh.getByRole('button').filter({ hasText: 'Peperone' })).toContainText(t('pantry:state.atHome'));
    await expect(fresh.getByRole('button').filter({ hasText: 'Carota' })).toHaveCount(0);
    await expectNoReload(page);
  });
});

/** A `YYYY-MM-DD` day as "a cosa serve" shows it in Italian ("mar 5"). */
function shortDay(day: string): string {
  const [y, m, d] = day.split('-').map(Number) as [number, number, number];
  return new Intl.DateTimeFormat('it', { weekday: 'short', day: 'numeric' }).format(new Date(y, m - 1, d));
}
