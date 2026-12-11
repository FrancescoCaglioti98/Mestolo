/**
 * Weekly plan (T21) against the real backend — UI part of step 4 of the acceptance test
 * (PIANO.md §6), without Proponimi (T25):
 *
 * - a dinner with 2 guests and their names, its leftovers put in one tap ("Avanzano N
 *   porzioni → Metti negli avanzi"), a meal out, "Ripeti una settimana passata",
 *   "saltato" and its undo, leftovers flagged (never emptied) when the origin changes;
 * - "Aggiungi al piano" from the recipe page, then the deletion of the recipe: the
 *   confirmation counts the planned meal and the slot is empty again (T11's open point);
 * - the cache rule: every step moves with client-side navigation (links of the app),
 *   so the plan, the recipe page and its confirmation must follow the mutations;
 * - the computer grid (7 × 2): a meal dragged onto an empty slot.
 *
 * "Today" is the browser clock (`setToday`) inside the weeks this spec owns
 * (data-registry.ts); recipe titles and guest names are its own too.
 */
import type { APIRequestContext, Locator, Page } from '@playwright/test';

import { setToday } from './support/clock';
import { addDays } from './support/data-registry';
import { t } from './support/i18n';
import { navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';
import { toast } from './support/toast';

const LASAGNE = 'E2E T21 Lasagne al forno';
const SOUP = 'E2E T21 Minestrone';
const MEATBALLS = 'E2E T21 Polpette al sugo';
const RISOTTO = 'E2E T21 Risotto alla zucca';
const OWN_TITLES = [LASAGNE, SOUP, MEATBALLS, RISOTTO];
const GUESTS = ['Ospite Ada', 'Ospite Bruno'];

const PAST_WEEK = '2027-02-22';
const WEEK = '2027-03-01';
const NEXT_WEEK = '2027-03-08';
const ADD_WEEK = '2027-03-15';
const DRAG_WEEK = '2027-03-22';

interface ApiSlot {
  id: number;
  date: string;
  meal: 'lunch' | 'dinner';
  kind: string;
  people: number;
  servings: number;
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

function find(slots: ApiSlot[], date: string, meal: 'lunch' | 'dinner'): ApiSlot {
  const slot = slots.find((s) => s.date === date && s.meal === meal);
  if (!slot) throw new Error(`no slot ${date} ${meal}`);
  return slot;
}

async function patchSlot(request: APIRequestContext, id: number, today: string, data: Record<string, unknown>) {
  const response = await request.patch(`/api/plan/slots/${id}?today=${today}`, { data });
  expect(response.status(), JSON.stringify(data)).toBe(200);
}

/** Empty the weeks of this spec (left by an earlier test: the database is shared). */
async function resetWeeks(request: APIRequestContext, weeks: string[]): Promise<void> {
  const people = await household(request);
  for (const monday of weeks) {
    for (const slot of await weekSlots(request, monday)) {
      if (slot.kind === 'empty' && slot.people === people && slot.guest_names.length === 0) continue;
      await patchSlot(request, slot.id, monday, { kind: 'empty', people, servings: people, guest_names: [] });
    }
  }
}

async function removeOwnRecipes(request: APIRequestContext): Promise<void> {
  const response = await request.get(`/api/recipes?today=${WEEK}&q=${encodeURIComponent('E2E T21')}`);
  const { items } = (await response.json()) as { items: { id: number; title: string }[] };
  for (const item of items.filter((recipe) => OWN_TITLES.includes(recipe.title))) {
    expect((await request.delete(`/api/recipes/${item.id}?today=${WEEK}`)).status()).toBe(204);
  }
}

async function createRecipe(request: APIRequestContext, title: string, servings = 2): Promise<number> {
  const response = await request.post(`/api/recipes?today=${WEEK}`, {
    data: { title, category: 'single_course', servings, ingredients_text: '200 g di riso' },
  });
  expect(response.status()).toBe(201);
  return ((await response.json()) as { id: number }).id;
}

/** The card of a meal in the plan page. */
function card(page: Page, date: string, meal: 'lunch' | 'dinner'): Locator {
  return page.locator(`[data-slot="${date}:${meal}"]`);
}

/** Open the sheet of a meal (the main button of its card). */
async function openSlot(page: Page, date: string, meal: 'lunch' | 'dinner'): Promise<Locator> {
  await card(page, date, meal).locator('button[aria-haspopup="dialog"]').click();
  const sheet = page.getByRole('dialog');
  await expect(sheet).toBeVisible();
  return sheet;
}

/** Close the visible toasts before a screenshot (they cover the plan). */
async function dismissToasts(page: Page): Promise<void> {
  const region = page.getByRole('region', { name: t('common:toast.viewport').replace('{hotkey}', 'F8') });
  const close = region.getByRole('button', { name: t('common:actions.close') });
  while ((await close.count()) > 0) await close.first().click();
}

async function pickRecipe(sheet: Locator, title: string): Promise<void> {
  await sheet.getByRole('searchbox', { name: t('plan:picker.search') }).fill(title);
  await sheet.getByRole('list', { name: t('plan:picker.results') }).getByRole('button', { name: title }).click();
}

test.describe('piano', () => {
  test.beforeEach(async ({ request }) => {
    await removeOwnRecipes(request);
    await resetWeeks(request, [PAST_WEEK, WEEK, NEXT_WEEK, ADD_WEEK, DRAG_WEEK]);
  });

  test('@flow pianifica una cena con 2 ospiti e i loro nomi e un pasto di avanzi', async ({
    page,
    request,
    captureScreenshot,
  }) => {
    test.setTimeout(90_000);
    const today = addDays(WEEK, 1); // Tuesday
    const monday = WEEK;
    const wednesday = addDays(WEEK, 2);
    const thursday = addDays(WEEK, 3);
    await createRecipe(request, LASAGNE, 6);
    const soupId = await createRecipe(request, SOUP);
    const meatballsId = await createRecipe(request, MEATBALLS);
    // A past week to repeat (Monday lunch is past in the shown week: not copied) and
    // yesterday's dinner, which can still be marked "saltato".
    const past = await weekSlots(request, PAST_WEEK, today);
    await patchSlot(request, find(past, PAST_WEEK, 'lunch').id, today, { recipe_id: soupId });
    await patchSlot(request, find(past, addDays(PAST_WEEK, 2), 'dinner').id, today, { recipe_id: meatballsId });
    const current = await weekSlots(request, WEEK, today);
    await patchSlot(request, find(current, monday, 'dinner').id, today, { recipe_id: soupId });

    await setToday(page, today, '10:00');
    await openApp(page, '/');
    await navigateByLink(page, page.getByRole('link', { name: t('common:nav.plan'), exact: true }), '/plan');
    await expect(page.getByRole('heading', { level: 2, name: '1–7 marzo' })).toBeVisible();
    await expect(page.locator('li[aria-current="date"]')).toContainText(t('plan:week.today'));
    await expect(page.locator('[data-slot]')).toHaveCount(14);
    // The main actions are in view without scrolling (390×844).
    await expect(page.getByRole('button', { name: t('plan:repeat.open') })).toBeInViewport({ ratio: 1 });
    await expect(page.getByRole('link', { name: t('plan:week.next') })).toBeInViewport({ ratio: 1 });

    // --- Tuesday dinner: a recipe in two taps
    let sheet = await openSlot(page, today, 'dinner');
    await pickRecipe(sheet, LASAGNE);
    await expect(sheet).toBeHidden();
    await expect(card(page, today, 'dinner')).toContainText(LASAGNE);

    // --- 2 guests with their names, 5 servings → 2 spare servings
    sheet = await openSlot(page, today, 'dinner');
    const people = sheet.getByRole('group', { name: t('plan:people.label') });
    await people.getByRole('button', { name: t('plan:people.increase') }).click();
    await people.getByRole('button', { name: t('plan:people.increase') }).click();
    await expect(people).toContainText(t('plan:slot.people_other', { count: 3 }));
    const nameField = sheet.getByRole('textbox', { name: t('plan:guests.add') });
    for (const name of GUESTS) {
      await nameField.fill(name);
      await nameField.press('Enter');
      await expect(sheet.getByRole('button', { name: t('plan:guests.remove', { name }) })).toBeVisible();
    }
    const servings = sheet.getByRole('group', { name: t('common:servings.label') });
    await expect(servings).toContainText(t('common:servings.count_other', { count: 3 }));
    await servings.getByRole('button', { name: t('common:servings.increase') }).click();
    await servings.getByRole('button', { name: t('common:servings.increase') }).click();
    await expect(servings).toContainText(t('common:servings.count_other', { count: 5 }));
    await expect(sheet).toContainText(t('plan:leftovers.spare_other', { count: 2 }));
    await captureScreenshot('plan-slot-sheet');
    await page.keyboard.press('Escape');
    await expect(sheet).toBeHidden();

    const dinner = card(page, today, 'dinner');
    await expect(dinner).toContainText(`${t('plan:slot.people_other', { count: 3 })} · ${GUESTS.join(', ')}`);
    await expect(dinner).toContainText(t('common:servings.count_other', { count: 5 }));
    await expect(dinner).toContainText(t('plan:leftovers.spare_other', { count: 2 }));

    // --- "Metti negli avanzi" in one tap: the first empty meal after (Wednesday lunch)
    await dinner.getByRole('button', { name: t('plan:leftovers.put') }).click();
    await expect(card(page, wednesday, 'lunch')).toContainText(t('plan:slot.leftoverOf', { title: LASAGNE }));
    await expect(toast(page, t('plan:leftovers.done', { meal: '' }))).toBeVisible();
    // Wednesday lunch is for 1 person: 1 serving is still left over.
    await expect(dinner).toContainText(t('plan:leftovers.spare_one', { count: 1 }));

    // --- Thursday dinner out
    sheet = await openSlot(page, thursday, 'dinner');
    await sheet.getByRole('button', { name: t('plan:kind.out'), exact: true }).click();
    await expect(sheet).toBeHidden();
    await expect(card(page, thursday, 'dinner')).toContainText(t('plan:kind.out'));

    // --- "Ripeti una settimana passata": only the empty slots from today on
    await page.getByRole('button', { name: t('plan:repeat.open') }).click();
    sheet = page.getByRole('dialog', { name: t('plan:repeat.title') });
    const pastWeek = sheet.getByRole('button').filter({ hasText: '22–28 febbraio' });
    await expect(pastWeek).toContainText(SOUP);
    await expect(pastWeek).toContainText(MEATBALLS);
    await pastWeek.click();
    await expect(toast(page, t('plan:repeat.done_one', { count: 1 }))).toBeVisible();
    await expect(sheet).toBeHidden();
    await expect(card(page, wednesday, 'dinner')).toContainText(MEATBALLS);
    await expect(card(page, monday, 'lunch')).toContainText(t('plan:kind.empty'));
    await dismissToasts(page);
    await page.evaluate(() => window.scrollTo(0, 0));
    await captureScreenshot('plan-week');

    // --- "Saltato" on yesterday's dinner, then undo
    const yesterday = card(page, monday, 'dinner');
    await yesterday.getByRole('button', { name: new RegExp(`^${t('plan:skip.mark')}:`) }).click();
    await expect(yesterday.getByText(t('plan:skip.skipped'), { exact: true })).toBeVisible();
    await yesterday.getByRole('button', { name: new RegExp(`^${t('plan:skip.undo')}`) }).click();
    await expect(yesterday.getByRole('button', { name: new RegExp(`^${t('plan:skip.mark')}:`) })).toBeVisible();
    // A future meal cannot be skipped (today's can).
    await expect(dinner.getByRole('button', { name: new RegExp(`^${t('plan:skip.mark')}:`) })).toBeVisible();
    await expect(card(page, wednesday, 'dinner').getByRole('button', { name: new RegExp(`^${t('plan:skip.mark')}:`) })).toHaveCount(0);

    // --- The origin changes recipe: the leftovers are flagged, not emptied; one tap clears them
    sheet = await openSlot(page, today, 'dinner');
    await sheet.getByRole('button', { name: t('plan:sheet.changeRecipe') }).click();
    await pickRecipe(sheet, SOUP);
    await expect(toast(page, t('plan:issue.flagged_one', { count: 1 }))).toBeVisible();
    const leftovers = card(page, wednesday, 'lunch');
    await expect(leftovers).toContainText(t('plan:issue.origin_changed'));
    await expect(leftovers).toContainText(t('plan:slot.leftoverOf', { title: LASAGNE }));
    sheet = await openSlot(page, wednesday, 'lunch');
    await expect(sheet.getByRole('alert')).toContainText(t('plan:issue.origin_changed'));
    await sheet.getByRole('button', { name: t('plan:issue.clear') }).click();
    await expect(sheet).toBeHidden();
    await expect(leftovers).toContainText(t('plan:kind.empty'));

    // The other way round: the empty slot offers the leftovers of an earlier meal.
    sheet = await openSlot(page, wednesday, 'lunch');
    await sheet.getByRole('list', { name: t('plan:sheet.leftoversFrom') }).getByRole('button').filter({ hasText: SOUP }).click();
    await expect(sheet).toBeHidden();
    await expect(leftovers).toContainText(t('plan:slot.leftoverOf', { title: SOUP }));

    // A long press (here a right click) on "Metti negli avanzi" chooses the slot.
    await dinner.getByRole('button', { name: t('plan:leftovers.put') }).click({ button: 'right' });
    sheet = page.getByRole('dialog', { name: t('plan:leftovers.chooseTitle') });
    const choices = sheet.getByRole('list').getByRole('button');
    await expect(choices).toHaveCount(1); // Thursday lunch: Wednesday dinner is planned, Thursday dinner is out
    await choices.click();
    await expect(sheet).toBeHidden();
    await expect(card(page, thursday, 'lunch')).toContainText(t('plan:slot.leftoverOf', { title: SOUP }));

    // The server has what the screen shows.
    const saved = find(await weekSlots(request, WEEK, today), today, 'dinner');
    expect(saved).toMatchObject({ kind: 'recipe', people: 3, servings: 5, guest_names: GUESTS });

    // --- Next week and back (client-side links)
    await navigateByLink(page, page.getByRole('link', { name: t('plan:week.next') }), `/plan?week=${NEXT_WEEK}`);
    await expect(page.getByRole('heading', { level: 2, name: '8–14 marzo' })).toBeVisible();
    await expect(page.locator('li[aria-current="date"]')).toHaveCount(0);
    await navigateByLink(page, page.getByRole('link', { name: t('plan:week.current') }), '/plan');
    await expect(card(page, today, 'dinner')).toContainText(SOUP);

    // The computer layout of the same week: a 7 × 2 grid.
    await page.setViewportSize({ width: 1440, height: 900 });
    await dismissToasts(page);
    const lunchBox = await card(page, monday, 'lunch').boundingBox();
    const nextLunchBox = await card(page, addDays(monday, 6), 'lunch').boundingBox();
    expect(Math.abs((lunchBox?.y ?? 0) - (nextLunchBox?.y ?? 1))).toBeLessThan(2);
    await captureScreenshot('plan-week', { project: 'desktop' });
    await openSlot(page, today, 'dinner');
    await captureScreenshot('plan-slot-sheet', { project: 'desktop' });
  });

  test('@flow "Aggiungi al piano" dalla scheda ricetta, poi l\'eliminazione conta il pasto', async ({
    page,
    request,
    captureScreenshot,
  }) => {
    test.setTimeout(60_000);
    const today = ADD_WEEK;
    const recipeId = await createRecipe(request, RISOTTO);

    await setToday(page, today, '09:00');
    await openApp(page, '/');
    await navigateByLink(page, page.getByRole('link', { name: t('common:nav.recipes'), exact: true }), '/recipes');
    await page.getByRole('searchbox', { name: t('recipes:search.label') }).fill(RISOTTO);
    await navigateByLink(
      page,
      page.getByRole('list', { name: t('recipes:list.results') }).getByRole('link').filter({ hasText: RISOTTO }),
      `/recipes/${recipeId}`,
    );
    const actions = page.getByRole('group', { name: t('recipes:detail.actions') });
    await expect(actions).toBeInViewport({ ratio: 1 });
    await expect(actions.getByRole('button').first()).toHaveText(t('plan:add.open'));

    // The next 14 meals, one tap chooses.
    await actions.getByRole('button', { name: t('plan:add.open') }).click();
    const sheet = page.getByRole('dialog', { name: t('plan:add.title') });
    await expect(sheet.getByRole('region')).toHaveCount(7);
    await expect(sheet.getByRole('button')).toHaveCount(15); // 14 meals + close
    await captureScreenshot('plan-add-to-plan');
    await page.setViewportSize({ width: 1440, height: 900 });
    await captureScreenshot('plan-add-to-plan', { project: 'desktop' });
    await page.setViewportSize({ width: 390, height: 844 });
    const mondayRegion = sheet.getByRole('region').first();
    await mondayRegion.getByRole('button', { name: new RegExp(t('plan:meal.dinner')) }).click();
    await expect(toast(page, t('plan:add.done', { meal: '' }))).toBeVisible();
    await expect(sheet).toBeHidden();

    // The plan shows it (client-side navigation: the cache followed the change).
    await navigateByLink(page, page.getByRole('link', { name: t('common:nav.plan'), exact: true }), '/plan');
    await expect(card(page, today, 'dinner')).toContainText(RISOTTO);

    // Back to the recipe from the slot sheet: the deletion counts the planned meal.
    const slotSheet = await openSlot(page, today, 'dinner');
    await navigateByLink(page, slotSheet.getByRole('link', { name: t('plan:sheet.openRecipe') }), `/recipes/${recipeId}`);
    await page.getByRole('button', { name: t('recipes:detail.more') }).click();
    await page.getByRole('dialog', { name: t('recipes:detail.more') }).getByRole('button', { name: t('recipes:detail.delete') }).click();
    const confirm = page.getByRole('dialog', { name: t('recipes:delete.title', { title: RISOTTO }) });
    await expect(confirm).toContainText(t('recipes:delete.futureMeals_one', { count: 1 }));
    await confirm.getByRole('button', { name: t('recipes:delete.confirm'), exact: true }).click();
    await expect(page).toHaveURL(/\/recipes$/);

    await navigateByLink(page, page.getByRole('link', { name: t('common:nav.plan'), exact: true }), '/plan');
    await expect(card(page, today, 'dinner')).toContainText(t('plan:kind.empty'));
    await expect(card(page, today, 'dinner')).not.toContainText(RISOTTO);
  });

  test('computer: un pasto trascinato su uno slot vuoto si sposta', async ({ page, request }, testInfo) => {
    test.skip(testInfo.project.name !== 'desktop', 'dragging is for the computer grid (mouse)');
    const today = DRAG_WEEK;
    const meatballsId = await createRecipe(request, MEATBALLS);
    const slots = await weekSlots(request, DRAG_WEEK, today);
    await patchSlot(request, find(slots, today, 'dinner').id, today, { recipe_id: meatballsId, people: 2 });

    await setToday(page, today, '09:00');
    await openApp(page, '/plan');
    const source = card(page, today, 'dinner');
    const target = card(page, addDays(today, 2), 'lunch');
    await expect(source).toContainText(MEATBALLS);
    await source.dragTo(target);
    await expect(target).toContainText(MEATBALLS);
    await expect(target).toContainText(t('plan:slot.people_other', { count: 2 }));
    await expect(source).toContainText(t('plan:kind.empty'));
    const moved = find(await weekSlots(request, DRAG_WEEK, today), addDays(today, 2), 'lunch');
    expect(moved).toMatchObject({ kind: 'recipe', people: 2 });
  });
});
