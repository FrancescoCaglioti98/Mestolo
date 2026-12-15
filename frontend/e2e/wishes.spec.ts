/**
 * Wishes of the week (T23) against the real backend — UI part of step 3 of the acceptance
 * test (PIANO.md §6, "voglie della settimana: un tag e una parola"; the recipe "da
 * provare" is T11's filter):
 *
 * - the criterion of T23: on the plan, the "Voglie della settimana" row (closed, one
 *   line) opens with a tap; a tag of the recipe book, a free word and an ingredient to
 *   use from the catalog are set in a few taps and saved at once;
 * - an ingredient to use from the pantry (a product expiring within 5 days) shows by
 *   itself; once it is "Finito" in the pantry it is gone from the row — reached with
 *   the links of the app only, so a pantry mutation that forgot `invalidateKitchen`
 *   (plan prefix) would still show it;
 * - the wishes belong to their week (the next week has none).
 *
 * "Today" is the browser clock inside the weeks this spec owns (data-registry.ts); the
 * recipes, the tag and the pantry product are its own too.
 */
import type { APIRequestContext, Locator, Page } from '@playwright/test';

import { setToday } from './support/clock';
import { addDays } from './support/data-registry';
import { t } from './support/i18n';
import { expectNoReload, navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';
import { MORE_TAGS } from './support/wishes';
import { toast } from './support/toast';

/**
 * Used by three recipes. Whether it is among the first chips or behind "Altri (N)" depends
 * on the tags the other specs left in the shared database: `chooseTag` works either way.
 */
const TAG = 'e2e-t23-mare';
const RECIPES = ['E2E T23 Orata al forno', 'E2E T23 Spigola al sale', 'E2E T23 Branzino in crosta'];
const PRODUCT = 'E2E T23 Burrata';
/** How the app shows the text product (normalized key, capital first letter). */
const PRODUCT_SHOWN = 'E2e t23 burrata';
const WORD = 'al forno';

/** A `YYYY-MM-DD` day as the row shows it in Italian ("9 set"). */
function shortDay(day: string): string {
  const [y, m, d] = day.split('-').map(Number) as [number, number, number];
  return new Intl.DateTimeFormat('it', { day: 'numeric', month: 'short' }).format(new Date(y, m - 1, d));
}

async function setUp(request: APIRequestContext, monday: string, weeks: readonly string[]): Promise<void> {
  for (const title of RECIPES) {
    const found = await request.get(`/api/recipes?${new URLSearchParams({ today: monday, q: title }).toString()}`);
    const items = ((await found.json()) as { items: { title: string }[] }).items;
    if (items.some((item) => item.title === title)) continue;
    const created = await request.post(`/api/recipes?today=${monday}`, {
      data: { title, category: 'main_course', tags: [TAG], servings: 2, ingredients_text: '1 pesce' },
    });
    expect(created.status()).toBe(201);
  }
  for (const week of weeks) {
    const reset = await request.put(`/api/wishes?today=${monday}&week=${week}`, {
      data: { tags: [], words: [], ingredients: [] },
    });
    expect(reset.status()).toBe(200);
  }
  // Bought on Monday, expires on Thursday: an ingredient to use (D4: within 5 days).
  const added = await request.post(`/api/pantry/products?today=${monday}`, {
    data: { label: PRODUCT, expires_on: addDays(monday, 3) },
  });
  expect(added.status()).toBe(201);
}

async function goTo(page: Page, section: 'plan' | 'pantry'): Promise<void> {
  await navigateByLink(page, page.getByRole('link', { name: t(`common:nav.${section}`), exact: true }), `/${section}`);
}

function wishesRow(page: Page): { row: Locator; toggle: Locator } {
  const row = page.getByTestId('wishes-row');
  return { row, toggle: row.getByRole('button', { name: new RegExp(`^${t('wishes:title')}`) }) };
}

/**
 * One tap on the chip of `tag` (after "Altri" if it is not among the first chips, then
 * "Meno": a selected tag stays among the visible chips). Returns the chip. With a rich
 * shared database the tag may be behind "Altri" (FIX-23: `MAX_TAG_CHIPS` = 6).
 */
async function chooseTag(row: Locator, tag: string): Promise<Locator> {
  const tags = row.getByRole('list', { name: t('wishes:tags.label') });
  const chip = tags.getByRole('button', { name: tag, exact: true });
  const more = row.getByRole('button', { name: MORE_TAGS });
  // The tags load with their own query: wait for them before looking for the chip.
  await expect(chip.or(more).first()).toBeVisible();
  const hidden = (await chip.count()) === 0;
  if (hidden) await more.click();
  await chip.click();
  await expect(chip).toHaveAttribute('aria-pressed', 'true');
  if (hidden) await row.getByRole('button', { name: t('wishes:tags.less'), exact: true }).click();
  await expect(chip).toHaveAttribute('aria-pressed', 'true');
  return chip;
}

async function openRow(page: Page): Promise<Locator> {
  const { row, toggle } = wishesRow(page);
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-expanded', 'true');
  return row;
}

test('@flow imposta una voglia e un ingrediente da usare', async ({ page, request, specData, captureScreenshot }) => {
  const monday = specData.weeks[0]!;
  const nextWeek = specData.weeks[1]!;
  const expiry = addDays(monday, 3);
  await setUp(request, monday, specData.weeks);
  await setToday(page, monday);
  await openApp(page, '/');
  await goTo(page, 'plan');

  // Closed: one line, with the product expiring from the pantry already in the summary.
  const { toggle } = wishesRow(page);
  await expect(toggle).toContainText(PRODUCT_SHOWN);
  const row = await openRow(page);
  const fromPantry = row.getByTestId('wish-from-pantry');
  await expect(fromPantry).toHaveText(
    t('wishes:ingredients.fromPantry.expiring_soon', { name: PRODUCT_SHOWN, date: shortDay(expiry) }),
  );
  // It comes from the pantry: no "remove" here.
  await expect(row.getByRole('button', { name: t('wishes:remove', { name: PRODUCT_SHOWN }) })).toHaveCount(0);

  // A tag of the recipe book: one tap (two more if it is behind "Altri").
  const tag = await chooseTag(row, TAG);

  // A free word.
  await row.getByRole('textbox', { name: t('wishes:words.add') }).fill(WORD);
  await row.getByRole('textbox', { name: t('wishes:words.add') }).press('Enter');
  await expect(row.getByRole('button', { name: t('wishes:remove', { name: WORD }) })).toBeVisible();

  // An ingredient to use from the catalog: search, one tap on the result.
  await row.getByRole('searchbox', { name: t('wishes:ingredients.add') }).fill('zucch');
  await row
    .getByRole('list', { name: t('wishes:ingredients.results') })
    .getByRole('button', { name: 'Zucchina', exact: true })
    .click();
  await expect(row.getByRole('button', { name: t('wishes:remove', { name: 'Zucchina' }) })).toBeVisible();
  await expect(row.getByRole('searchbox', { name: t('wishes:ingredients.add') })).toHaveValue('');

  // Saved at once: the server has what the screen shows (the pantry product is not stored).
  await expect
    .poll(async () => {
      const response = await request.get(`/api/wishes?today=${monday}&week=${monday}`);
      const data = (await response.json()) as { tags: string[]; words: string[]; ingredients: { key: string }[] };
      return { tags: data.tags, words: data.words, ingredients: data.ingredients.map((item) => item.key) };
    })
    .toEqual({ tags: [TAG], words: [WORD], ingredients: ['zucchini'] });

  // The main actions of the plan stay in view at 390×844 with the row open.
  await expect(page.getByRole('button', { name: t('plan:repeat.open') })).toBeInViewport();
  await expect(toggle).toBeInViewport();
  await captureScreenshot('plan-wishes');

  // The product is finished in the pantry (links of the app): it leaves the row by itself.
  await goTo(page, 'pantry');
  await page
    .getByRole('list', { name: t('pantry:list.label', { tab: t('pantry:tabs.fresh') }) })
    .getByRole('button')
    .filter({ hasText: PRODUCT_SHOWN })
    .click();
  await page.getByRole('dialog', { name: PRODUCT_SHOWN }).getByRole('button', { name: t('pantry:sheet.finished') }).click();
  await expect(toast(page, t('pantry:done.finished', { name: PRODUCT_SHOWN }))).toBeVisible();
  await goTo(page, 'plan');
  await expect(toggle).toContainText(`${TAG} · ${WORD} · Zucchina`);
  await expect(toggle).not.toContainText(PRODUCT_SHOWN);
  await openRow(page);
  await expect(row.getByTestId('wish-from-pantry')).toHaveCount(0);
  await expect(tag).toHaveAttribute('aria-pressed', 'true');

  // The wishes belong to their week.
  await navigateByLink(page, page.getByRole('link', { name: t('plan:week.next') }), `/plan?week=${nextWeek}`);
  await expect(toggle).toContainText(t('wishes:none'));
  await navigateByLink(page, page.getByRole('link', { name: t('plan:week.current') }), '/plan');
  await expect(toggle).toContainText(`${TAG} · ${WORD} · Zucchina`);
  await expectNoReload(page);

  // The computer layout with the row open (the toasts closed first).
  await page.clock.fastForward(6_000);
  await expect(page.getByRole('region', { name: t('common:toast.viewport').replace('{hotkey}', 'F8') }).getByRole('listitem')).toHaveCount(0);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.mouse.move(1400, 880);
  await expect(page.getByRole('button', { name: t('plan:repeat.open') })).toBeInViewport();
  await captureScreenshot('plan-wishes', { project: 'desktop' });
});
