/**
 * The typical week (PIANO.md §5.3) — step 12 of the acceptance test (§6), T60.
 *
 * 14 meals, one shop, no guests, a recipe book already filled, a pantry already started.
 * The whole week is walked in the browser (phone viewport, client-side navigation only,
 * the browser clock moves the days) and the `taps` fixture counts every tap and typing
 * asked by Mestolo; opening the app and the navigation entries are not counted (§5.3; the
 * "next week" arrow of the plan is a link, i.e. navigation). The test fails above 15.
 *
 *   Domenica, pianificazione   Proponimi 1 + "cambia" su due proposte 2 + Accetta tutto 1
 *   Prima della spesa          Controlla prima di uscire: 5 voci, un tocco ciascuna
 *   (con Bring!)               Invia a Bring! 1
 *   Ho fatto la spesa          apri 1 + togli una voce non trovata 1 + Conferma 1
 *   Durante la settimana       card in home, domande: 0 obbligatori (si ignorano)
 *   Totale                     12 (13 con Bring!)
 *
 * Both variants run on the server with the fake Bring! account (its own database): the
 * stocks and manual items of the specs on the main server would otherwise change the
 * list. The setup through the API is the premise of §5.3 (recipes, pantry), not counted.
 * Data in `support/typical-week.ts` (November and December 2028).
 */
import type { APIRequestContext, Page } from '@playwright/test';

import { advanceDays, setToday } from './support/clock';
import { addDays } from './support/data-registry';
import { BRING_APP_URL } from './support/env';
import { t } from './support/i18n';
import { openApp } from './support/navigation';
import type { TapCounter } from './support/taps';
import { expect, test } from './support/test';
import { toast } from './support/toast';
import { VARIANTS, WITH_BRING, WITHOUT_BRING, type WeekVariant } from './support/typical-week';

test.use({ baseURL: BRING_APP_URL });

const DEFAULT_SETTINGS = { household_size: 1, language: 'it', bring_list: null };
/** Expected totals of §5.3. */
const EXPECTED = { withoutBring: 12, withBring: 13 };

interface ApiSlot {
  id: number;
  date: string;
  meal: 'lunch' | 'dinner';
  kind: string;
  draft: unknown;
  people: number;
  guest_names: string[];
}

async function weekSlots(request: APIRequestContext, monday: string, today: string): Promise<ApiSlot[]> {
  const response = await request.get(`/api/plan?today=${today}&week=${monday}`);
  expect(response.status()).toBe(200);
  return ((await response.json()) as { slots: ApiSlot[] }).slots;
}

/** Recipes of both variants are deleted before each test: only the variant's own remain. */
async function removeOwnRecipes(request: APIRequestContext, today: string): Promise<void> {
  const response = await request.get(`/api/recipes?today=${today}&q=${encodeURIComponent('E2E T60')}`);
  const { items } = (await response.json()) as { items: { id: number; title: string }[] };
  const own = new Set(VARIANTS.flatMap((variant) => variant.recipes.map((recipe) => recipe.title)));
  for (const item of items.filter((recipe) => own.has(recipe.title))) {
    expect((await request.delete(`/api/recipes/${item.id}?today=${today}`)).status()).toBe(204);
  }
}

/** The planned week starts empty (no drafts, the household's default people). */
async function resetWeek(request: APIRequestContext, variant: WeekVariant): Promise<void> {
  const settings = (await (await request.get('/api/settings')).json()) as { household_size: number };
  const people = settings.household_size;
  for (const slot of await weekSlots(request, variant.monday, variant.sunday)) {
    if (slot.kind === 'empty' && !slot.draft && slot.people === people && slot.guest_names.length === 0) continue;
    const response = await request.patch(`/api/plan/slots/${slot.id}?today=${variant.sunday}`, {
      data: { kind: 'empty', people, servings: people, guest_names: [] },
    });
    expect(response.status()).toBe(200);
  }
}

/** The recipe book of the variant: favourites (they win Proponimi), every line recognized. */
async function createRecipes(request: APIRequestContext, variant: WeekVariant): Promise<void> {
  const shared = variant.shared.map((line) => line.line).join('\n');
  for (const recipe of variant.recipes) {
    const response = await request.post(`/api/recipes?today=${variant.sunday}`, {
      data: {
        title: recipe.title,
        category: recipe.category,
        servings: 1,
        ingredients_text: `${recipe.fresh}\n${shared}`,
      },
    });
    expect(response.status()).toBe(201);
    const created = (await response.json()) as { id: number; ingredients: { raw_text: string; ingredient_id: string | null }[] };
    const recognized = created.ingredients.map((line) => line.ingredient_id);
    expect(recognized, `${recipe.title}: every line recognized`).toEqual([
      recipe.freshKey,
      ...variant.shared.map((line) => line.key),
    ]);
    const flags = await request.patch(`/api/recipes/${created.id}?today=${variant.sunday}`, { data: { is_favorite: true } });
    expect(flags.status()).toBe(200);
  }
}

/** The pantry "already started": some products bought days or weeks before the week. */
async function startPantry(request: APIRequestContext, variant: WeekVariant): Promise<void> {
  for (const line of variant.shared) {
    if (line.bought === null) continue;
    const day = addDays(variant.monday, -line.bought.daysBefore);
    const response = await request.post(`/api/pantry/products?today=${day}`, {
      data: { ingredient_id: line.key, quantity: { amount: line.bought.amount, unit: line.bought.unit } },
    });
    expect(response.status()).toBe(201);
  }
}

function navLink(page: Page, section: 'today' | 'plan' | 'shopping') {
  return page.getByRole('link', { name: t(`common:nav.${section}`), exact: true });
}

async function walkTheWeek(page: Page, taps: TapCounter, variant: WeekVariant): Promise<void> {
  const { sunday, monday } = variant;

  // --- Sunday evening: plan the next week ---------------------------------------------
  await setToday(page, sunday, '18:00');
  await openApp(page, '/');
  taps.moment('Domenica, pianificazione');
  await taps.navigate(navLink(page, 'plan'), '/plan');
  await taps.navigate(page.getByRole('link', { name: t('plan:week.next') }), `/plan?week=${monday}`);
  await expect(page.locator('[data-slot]')).toHaveCount(14);
  await taps.tap(page.getByRole('button', { name: t('plan:proposals.propose') }), 'Proponimi');
  const drafts = page.locator('[data-draft="true"]');
  await expect(drafts).toHaveCount(14);
  for (const [day, meal] of [
    [addDays(monday, 1), 'dinner'],
    [addDays(monday, 3), 'lunch'],
  ] as const) {
    const slot = page.locator(`[data-slot="${day}:${meal}"]`);
    const before = await slot.textContent();
    await taps.tap(slot.getByRole('button', { name: new RegExp(`^${t('plan:proposals.change')}`) }), 'cambia');
    await expect(slot).not.toHaveText(before ?? '');
    await expect(slot).toHaveAttribute('data-draft', 'true');
  }
  await taps.tap(page.getByRole('button', { name: t('plan:proposals.acceptAll') }), 'Accetta tutto');
  await expect(drafts).toHaveCount(0);
  await expect(page.locator('[data-slot][data-kind="recipe"]')).toHaveCount(14);
  await expect(page.locator('[data-slot][data-kind="recipe"]').filter({ hasText: 'E2E T60' })).toHaveCount(14);

  // --- Monday: "Controlla prima di uscire", then the shop -------------------------------
  await advanceDays(page, 1);
  taps.moment('Prima della spesa');
  await taps.navigate(navLink(page, 'shopping'), '/shopping');
  const check = page.getByRole('list', { name: t('shopping:check.label') });
  const expected = variant.shared.filter((line) => line.check !== null);
  await expect(check.locator('[data-item]')).toHaveCount(expected.length);
  for (const line of expected) {
    const row = check.locator(`[data-item="${line.key}"]`);
    const answer = line.check === 'have' ? t('shopping:check.have') : t('shopping:check.toBuy');
    await taps.tap(row.getByRole('button', { name: answer }), `Controlla: ${line.key} → ${line.check}`);
    await expect(row).toHaveCount(0);
  }
  await expect(check).toHaveCount(0); // closes by itself when empty (§4.7)

  if (variant.bring) {
    taps.moment('Al supermercato con Bring!');
    const sent = page.waitForResponse((response) => response.url().includes('/api/bring/send'));
    await taps.tap(page.getByRole('button', { name: t('bring:send.action') }), 'Invia a Bring!');
    expect((await sent).status()).toBe(200);
    await expect(toast(page, 'Casa')).toBeVisible();
    taps.moment('A casa, dopo la spesa');
  } else {
    taps.moment('Al supermercato');
  }
  await taps.tap(page.getByRole('button', { name: t('shopping:bulk.open') }), 'Ho fatto la spesa');
  const sheet = page.getByRole('dialog', { name: t('shopping:bulk.title') });
  const boxes = sheet.getByRole('checkbox');
  const count = await boxes.count();
  expect(count).toBeGreaterThan(1);
  const notFound = boxes.first();
  await taps.tap(notFound, 'togli una voce non trovata');
  await expect(notFound).toHaveAttribute('aria-checked', 'false');
  await taps.tap(sheet.getByRole('button', { name: t('shopping:bulk.confirm', { count: count - 1 }) }), 'Conferma');
  await expect(sheet).toBeHidden();
  await expect(toast(page, t('shopping:bulk.done_other', { count: count - 1 }))).toBeVisible();
  // Only the item not found is still to buy.
  await expect(page.getByRole('button', { name: t('shopping:bulk.open') })).toBeVisible();

  // --- During the week: meals counted in silence, cards and questions ignored ------------
  taps.moment('Durante la settimana');
  await advanceDays(page, 2); // Wednesday: Monday and Tuesday are done
  await taps.navigate(navLink(page, 'today'), '/');
  await expect(page.getByRole('region', { name: t('cards:section') })).toBeVisible();
  await advanceDays(page, 4); // Sunday: the cards of Tuesday expired without an answer
  await taps.navigate(navLink(page, 'plan'), '/plan');
  await taps.navigate(navLink(page, 'today'), '/');
  // Sunday's meals of the planned week, ready to cook: nothing asked first.
  const meals = page.getByRole('region', { name: t('today:meals.title') });
  await expect(meals.getByText(/E2E T60/).first()).toBeVisible();
}

test.describe('Settimana tipo (§5.3, passo 12)', () => {
  test.beforeEach(async ({ request }) => {
    await request.patch('/api/settings', { data: DEFAULT_SETTINGS });
  });

  test.afterEach(async ({ request }) => {
    await request.patch('/api/settings', { data: DEFAULT_SETTINGS });
  });

  for (const [variant, total] of [
    [WITHOUT_BRING, EXPECTED.withoutBring],
    [WITH_BRING, EXPECTED.withBring],
  ] as const) {
    test(`@flow settimana tipo ${variant.name}: ${total} tocchi, entro 15`, async ({ page, request, taps, captureScreenshot }) => {
      test.setTimeout(120_000);
      await removeOwnRecipes(request, variant.sunday);
      await resetWeek(request, variant);
      await createRecipes(request, variant);
      await startPantry(request, variant);
      if (variant.bring) {
        // Chosen once in the settings menu, not part of a week.
        expect((await request.patch('/api/settings', { data: { bring_list: 'fake-home' } })).status()).toBe(200);
      }

      await walkTheWeek(page, taps, variant);
      await captureScreenshot(variant.bring ? 'typical-week-bring-sunday' : 'typical-week-sunday');

      expect(taps.total).toBe(total);
      await taps.expectWithinBudget();
    });
  }
});
