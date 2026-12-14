/**
 * Proponimi (T25) against the real backend — UI part of step 4 of the acceptance test
 * (PIANO.md §6) and the planning moment of the typical week (§5.3):
 *
 * - "Proponimi → cambia → Accetta tutto": drafts only on the empty meals from today; the
 *   free, out, leftover, planned and past meals are not touched; the taps are counted
 *   (Proponimi 1 + "cambia" on two drafts 2 + "Accetta tutto" 1); a dessert as strong as
 *   the other recipes is never a draft, not even after "cambia" (D14 a, FIX-15);
 * - the shopping list follows the accepted meals (client-side navigation: the cache rule);
 * - a tap on a draft accepts it; "Scarta le proposte" removes the others;
 * - computer: a draft dragged onto another meal is accepted there.
 *
 * The recipe book is shared with the other specs: this spec's recipes are "da provare",
 * favourites and match the week's wish (its own tag), so they win the proposals. "Today"
 * is the browser clock inside the weeks of this spec (data-registry.ts, January 2028).
 */
import type { APIRequestContext, Locator, Page } from '@playwright/test';

import { setToday } from './support/clock';
import { addDays } from './support/data-registry';
import { t } from './support/i18n';
import { navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';

const PREFIX = 'E2E T25';
const TAG = 'e2e-t25';
const SPECIAL = 'E2E T25 mix della casa';
const PLANNED = 'E2E T25 Minestra del giovedì';
/** D14 (a): "da provare", favourite and with the wish's tag, but a dessert: never a draft. */
const DESSERT = 'E2E T25 Tiramisù della domenica';
const PROPOSED = [
  'E2E T25 Orzotto ai funghi',
  'E2E T25 Frittata di erbe',
  'E2E T25 Pasta fredda',
  'E2E T25 Polenta e spezzatino',
  'E2E T25 Vellutata di ceci',
  'E2E T25 Torta rustica',
];
const OWN_TITLES = [PLANNED, DESSERT, ...PROPOSED];

const WEEK = '2028-01-03';
const TAP_WEEK = '2028-01-10';
const DRAG_WEEK = '2028-01-17';

type Meal = 'lunch' | 'dinner';

interface ApiSlot {
  id: number;
  date: string;
  meal: Meal;
  kind: string;
  recipe: { id: number; title: string } | null;
  draft: { recipe: { id: number; title: string } } | null;
  people: number;
  guest_names: string[];
}

async function household(request: APIRequestContext): Promise<number> {
  return ((await (await request.get('/api/settings')).json()) as { household_size: number }).household_size;
}

async function weekSlots(request: APIRequestContext, monday: string, today = monday): Promise<ApiSlot[]> {
  const response = await request.get(`/api/plan?today=${today}&week=${monday}`);
  expect(response.status()).toBe(200);
  return ((await response.json()) as { slots: ApiSlot[] }).slots;
}

function find(slots: ApiSlot[], date: string, meal: Meal): ApiSlot {
  const slot = slots.find((s) => s.date === date && s.meal === meal);
  if (!slot) throw new Error(`no slot ${date} ${meal}`);
  return slot;
}

async function patchSlot(request: APIRequestContext, id: number, today: string, data: Record<string, unknown>) {
  const response = await request.patch(`/api/plan/slots/${id}?today=${today}`, { data });
  expect(response.status(), JSON.stringify(data)).toBe(200);
  return (await response.json()) as { slot: ApiSlot };
}

/** Empty the weeks of this spec (and their drafts) and their wishes: the database is shared. */
async function resetWeeks(request: APIRequestContext, weeks: string[]): Promise<void> {
  const people = await household(request);
  for (const monday of weeks) {
    for (const slot of await weekSlots(request, monday)) {
      if (slot.kind === 'empty' && !slot.draft && slot.people === people && slot.guest_names.length === 0) continue;
      await patchSlot(request, slot.id, monday, { kind: 'empty', people, servings: people, guest_names: [] });
    }
    const wishes = await request.put(`/api/wishes?today=${monday}&week=${monday}`, {
      data: { tags: [TAG], words: [], ingredients: [] },
    });
    expect(wishes.status()).toBe(200);
  }
}

async function removeOwnRecipes(request: APIRequestContext): Promise<void> {
  const response = await request.get(`/api/recipes?today=${WEEK}&q=${encodeURIComponent(PREFIX)}`);
  const { items } = (await response.json()) as { items: { id: number; title: string }[] };
  for (const item of items.filter((recipe) => OWN_TITLES.includes(recipe.title))) {
    expect((await request.delete(`/api/recipes/${item.id}?today=${WEEK}`)).status()).toBe(204);
  }
}

/** A recipe of this spec: "da provare", favourite, with the tag of the week's wish. */
async function createRecipe(
  request: APIRequestContext,
  title: string,
  ingredients: string,
  category = 'single_course',
): Promise<number> {
  const response = await request.post(`/api/recipes?today=${WEEK}`, {
    data: { title, category, servings: 2, tags: [TAG], ingredients_text: ingredients },
  });
  expect(response.status()).toBe(201);
  const id = ((await response.json()) as { id: number }).id;
  const flags = await request.patch(`/api/recipes/${id}?today=${WEEK}`, { data: { to_try: true, is_favorite: true } });
  expect(flags.status()).toBe(200);
  return id;
}

async function createRecipes(request: APIRequestContext): Promise<number> {
  for (const title of PROPOSED) await createRecipe(request, title, `1 ${SPECIAL}\n200 g di riso`);
  await createRecipe(request, DESSERT, '250 g di mascarpone', 'dessert');
  return createRecipe(request, PLANNED, '200 g di riso');
}

/** The card of a meal in the plan page. */
function card(page: Page, date: string, meal: Meal): Locator {
  return page.locator(`[data-slot="${date}:${meal}"]`);
}

function draftTitle(slot: Locator): Locator {
  return slot.getByRole('button', { name: new RegExp(`^${t('plan:proposals.acceptOne', { title: '', meal: '' }).split(':')[0]}`) });
}

test.describe('Proponimi', () => {
  test.beforeEach(async ({ request }) => {
    await removeOwnRecipes(request);
    await resetWeeks(request, [WEEK, TAP_WEEK, DRAG_WEEK]);
  });

  test('@flow Proponimi → cambia → Accetta tutto, senza toccare liberi, fuori, avanzi e passati', async ({
    page,
    request,
    captureScreenshot,
    taps,
  }) => {
    test.setTimeout(90_000);
    const today = addDays(WEEK, 3); // Thursday: Monday to Wednesday are past
    const friday = addDays(WEEK, 4);
    const weekend = [addDays(WEEK, 5), addDays(WEEK, 6)];
    const plannedId = await createRecipes(request);
    // Thursday lunch free, Thursday dinner planned for 1 with 2 servings (leftovers on
    // Friday lunch), Friday dinner out: only the 4 meals of the weekend are empty.
    const slots = await weekSlots(request, WEEK, today);
    await patchSlot(request, find(slots, today, 'lunch').id, today, { kind: 'free' });
    const dinner = find(slots, today, 'dinner');
    await patchSlot(request, dinner.id, today, { recipe_id: plannedId, people: 1, servings: 2 });
    const leftovers = await request.post(`/api/plan/slots/${dinner.id}/leftovers?today=${today}`, { data: {} });
    expect(leftovers.status()).toBe(200);
    await patchSlot(request, find(slots, friday, 'dinner').id, today, { kind: 'out' });
    const before = await weekSlots(request, WEEK, today);

    await setToday(page, today, '18:00');
    await openApp(page, '/');
    // The shopping list before: the planned soup only.
    await taps.navigate(page.getByRole('link', { name: t('common:nav.shopping'), exact: true }), '/shopping');
    await expect(page.getByText('riso', { exact: false }).first()).toBeVisible();
    await expect(page.getByText(SPECIAL)).toHaveCount(0);
    await taps.navigate(page.getByRole('link', { name: t('common:nav.plan'), exact: true }), '/plan');
    await expect(page.locator('[data-slot]')).toHaveCount(14);

    taps.moment('Pianificazione');
    const propose = page.getByRole('button', { name: t('plan:proposals.propose') });
    await expect(propose).toBeInViewport({ ratio: 1 });
    await taps.tap(propose, 'Proponimi');
    const drafts = page.locator('[data-draft="true"]');
    await expect(drafts).toHaveCount(4);
    for (const day of weekend) {
      for (const meal of ['lunch', 'dinner'] as const) {
        await expect(card(page, day, meal)).toHaveAttribute('data-draft', 'true');
        await expect(card(page, day, meal)).toContainText(PREFIX);
      }
    }
    // "Perché": positive reasons only, written by the UI.
    await expect(card(page, weekend[0]!, 'lunch').getByRole('list', { name: t('plan:proposals.reasons') })).toContainText(
      t('plan:proposals.reason.to_try'),
    );
    const acceptAll = page.getByRole('button', { name: t('plan:proposals.acceptAll') });
    await expect(acceptAll).toBeInViewport({ ratio: 1 });
    await expect(page.getByRole('button', { name: t('plan:proposals.discard') })).toBeInViewport({ ratio: 1 });
    await expect(card(page, today, 'lunch')).toContainText(t('plan:kind.free'));
    await expect(card(page, friday, 'lunch')).toContainText(t('plan:slot.leftoverOf', { title: PLANNED }));
    await expect(card(page, friday, 'dinner')).toContainText(t('plan:kind.out'));

    // "cambia" on two drafts: each one gets another recipe.
    for (const [day, meal] of [
      [weekend[0]!, 'dinner'],
      [weekend[1]!, 'lunch'],
    ] as const) {
      const slot = card(page, day, meal);
      const title = await draftTitle(slot).getAttribute('aria-label');
      await taps.tap(slot.getByRole('button', { name: new RegExp(`^${t('plan:proposals.change')}`) }), 'cambia');
      await expect(draftTitle(slot)).not.toHaveAttribute('aria-label', title ?? '');
      await expect(slot).toHaveAttribute('data-draft', 'true');
    }
    await expect(drafts.filter({ hasText: DESSERT })).toHaveCount(0);
    await card(page, weekend[0]!, 'lunch').scrollIntoViewIfNeeded();
    await captureScreenshot('proposals-drafts');
    await page.setViewportSize({ width: 1440, height: 900 });
    await captureScreenshot('proposals-drafts', { project: 'desktop' });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.evaluate(() => window.scrollTo(0, 0));
    await captureScreenshot('proposals-header');

    const proposed = (await weekSlots(request, WEEK, today)).filter((s) => s.draft);
    expect(proposed.map((s) => `${s.date}:${s.meal}`).sort()).toEqual(
      weekend.flatMap((day) => [`${day}:dinner`, `${day}:lunch`]).sort(),
    );

    await taps.tap(page.getByRole('button', { name: t('plan:proposals.acceptAll') }), 'Accetta tutto');
    await expect(drafts).toHaveCount(0);
    await expect(page.getByRole('button', { name: t('plan:proposals.acceptAll') })).toHaveCount(0);
    for (const slot of proposed) {
      await expect(card(page, slot.date, slot.meal)).toHaveAttribute('data-kind', 'recipe');
      await expect(card(page, slot.date, slot.meal)).toContainText(slot.draft!.recipe.title);
    }
    expect(taps.total).toBe(4);
    await taps.expectWithinBudget(4);

    // The server has what the screen shows; nothing else of the week changed.
    const after = await weekSlots(request, WEEK, today);
    for (const slot of after) {
      const old = find(before, slot.date, slot.meal);
      const accepted = proposed.find((p) => p.id === slot.id);
      if (accepted) {
        expect(slot).toMatchObject({ kind: 'recipe', draft: null, recipe: { id: accepted.draft!.recipe.id } });
      } else {
        expect({ kind: slot.kind, recipe: slot.recipe, draft: slot.draft }).toEqual({
          kind: old.kind,
          recipe: old.recipe,
          draft: null,
        });
      }
    }

    // The shopping list followed the accepted meals by itself (client-side navigation).
    await navigateByLink(page, page.getByRole('link', { name: t('common:nav.shopping'), exact: true }), '/shopping');
    await expect(page.getByText(SPECIAL).first()).toBeVisible();
  });

  test('@flow un tocco accetta una proposta, "Scarta le proposte" toglie le altre', async ({ page, request }) => {
    const today = addDays(TAP_WEEK, 5); // Saturday: 4 empty meals
    await createRecipes(request);
    await setToday(page, today, '09:00');
    await openApp(page, '/');
    await navigateByLink(page, page.getByRole('link', { name: t('common:nav.plan'), exact: true }), '/plan');
    await page.getByRole('button', { name: t('plan:proposals.propose') }).click();
    await expect(page.locator('[data-draft="true"]')).toHaveCount(4);

    const lunch = card(page, today, 'lunch');
    const label = (await draftTitle(lunch).getAttribute('aria-label')) ?? '';
    const title = OWN_TITLES.find((name) => label.includes(name));
    expect(title).toBeDefined();
    await draftTitle(lunch).click();
    await expect(lunch).toHaveAttribute('data-kind', 'recipe');
    await expect(lunch).toContainText(title!);
    await expect(page.getByRole('dialog')).toHaveCount(0); // a tap accepts, no sheet
    await expect(page.locator('[data-draft="true"]')).toHaveCount(3);

    await page.getByRole('button', { name: t('plan:proposals.discard') }).click();
    await expect(page.locator('[data-draft="true"]')).toHaveCount(0);
    await expect(lunch).toContainText(title!);
    await expect(card(page, today, 'dinner')).toContainText(t('plan:kind.empty'));
    const saved = await weekSlots(request, TAP_WEEK, today);
    expect(saved.filter((s) => s.draft)).toHaveLength(0);
    expect(find(saved, today, 'lunch')).toMatchObject({ kind: 'recipe', recipe: { title } });
  });

  test('computer: una proposta trascinata su un altro pasto viene accettata lì', async ({ page, request }, testInfo) => {
    test.skip(testInfo.project.name !== 'desktop', 'dragging is for the computer grid (mouse)');
    const today = addDays(DRAG_WEEK, 5);
    await createRecipes(request);
    const proposed = await request.post(`/api/plan/proposals?today=${today}&week=${DRAG_WEEK}`);
    expect(proposed.status()).toBe(200);
    const source = find(await weekSlots(request, DRAG_WEEK, today), today, 'lunch');
    const recipe = source.draft!.recipe;

    await setToday(page, today, '09:00');
    await openApp(page, '/plan');
    const target = card(page, addDays(today, 1), 'dinner');
    await card(page, today, 'lunch').dragTo(target);
    await expect(target).toHaveAttribute('data-kind', 'recipe');
    await expect(target).toContainText(recipe.title);
    await expect(card(page, today, 'lunch')).toContainText(t('plan:kind.empty'));
    await expect(card(page, today, 'lunch')).not.toHaveAttribute('data-draft', 'true');
    const saved = await weekSlots(request, DRAG_WEEK, today);
    expect(find(saved, addDays(today, 1), 'dinner')).toMatchObject({ kind: 'recipe', recipe: { id: recipe.id } });
    expect(find(saved, today, 'lunch')).toMatchObject({ kind: 'empty', draft: null });
  });
});
