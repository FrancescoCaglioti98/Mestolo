/**
 * The open wishes row stays short on a phone with a rich recipe book (FIX-23, T23;
 * PIANO.md §1 "schermate corte", §5.1: the main actions of a page in view at 390×844
 * without scrolling), against the real backend.
 *
 * The spec owns three side dishes (Proponimi never proposes them) that share
 * `MAX_TAGS` = 20 tags of a realistic recipe book, so the tag chips are always more than
 * the row shows, whatever the other specs left in the shared database (the wide two-word
 * tags come first alphabetically, so they are the chips when the counts tie), and its week
 * already has two words and four ingredients chosen. With the row open a tap on the
 * ingredient field must not scroll the page: "Proponimi" and "Ripeti una settimana" stay
 * between the app header and the bottom bar, and so does the field (the virtual keyboard
 * is the phone's business, not measured here). Without FIX-23 (12 chips, the chosen
 * wishes above the fields) the tap scrolls the page by about 500 px. The same holds with
 * "Altri" open, every tag shown (FIX-24: without it the tags wrap and the tap scrolls by
 * about 520 px), and the empty field's disabled "add" button has a name of its own. The
 * recipes are deleted after the test: 20 more tags used three times would fill the chips of
 * the other specs.
 */
import type { APIRequestContext, Locator, Page } from '@playwright/test';

import { setToday } from './support/clock';
import { t } from './support/i18n';
import { expectNoReload, navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';
import { MORE_TAGS } from './support/wishes';

const RECIPES = ['E2E FIX-23 Contorno ricco uno', 'E2E FIX-23 Contorno ricco due', 'E2E FIX-23 Contorno ricco tre'];
/** A rich recipe book: realistic tags, some of two words (`MAX_TAGS` per recipe). */
const RICH_TAGS = [
  'a base di pesce',
  'al cartoccio',
  'antispreco',
  'cena veloce',
  'comfort',
  'cucina di casa',
  'della nonna',
  'domenica',
  'estate',
  'inverno',
  'leggero',
  'legumi',
  'per ospiti',
  'piatto unico',
  'senza cottura',
  'speziato',
  'street food',
  'vegetariano',
  'veloce',
  'verdure',
];

/**
 * A week with a few wishes already chosen: their chips must not push the field down. The
 * tag is the last of the recipe book alphabetically, so it is not among the first chips
 * and the closed list has one chip more.
 */
const WISH_TAG = 'verdure';
const WORDS = ['al forno', 'qualcosa di fresco'];
const INGREDIENTS = ['Ricotta', 'Limoni', 'Basilico', 'Pane raffermo'];

async function ownRecipes(request: APIRequestContext, today: string): Promise<number[]> {
  const found = await request.get(`/api/recipes?${new URLSearchParams({ today, q: 'E2E FIX-23' }).toString()}`);
  const items = ((await found.json()) as { items: { id: number; title: string }[] }).items;
  return items.filter((item) => RECIPES.includes(item.title)).map((item) => item.id);
}

async function removeOwnRecipes(request: APIRequestContext, today: string): Promise<void> {
  for (const id of await ownRecipes(request, today)) {
    expect((await request.delete(`/api/recipes/${id}?today=${today}`)).status()).toBe(204);
  }
}

async function setUp(request: APIRequestContext, monday: string): Promise<void> {
  await removeOwnRecipes(request, monday);
  for (const title of RECIPES) {
    const created = await request.post(`/api/recipes?today=${monday}`, {
      data: { title, category: 'side_dish', tags: RICH_TAGS, servings: 2, ingredients_text: '1 zucchina' },
    });
    expect(created.status()).toBe(201);
  }
  const reset = await request.put(`/api/wishes?today=${monday}&week=${monday}`, {
    data: { tags: [WISH_TAG], words: WORDS, ingredients: INGREDIENTS.map((text) => ({ text })) },
  });
  expect(reset.status()).toBe(200);
}

/** The band of the screen not covered by the app header (top) and the bottom bar. */
async function visibleBand(page: Page): Promise<{ top: number; bottom: number }> {
  const header = await page.getByRole('banner').boundingBox();
  const bar = await page.getByRole('navigation', { name: t('common:shell.mainNav') }).boundingBox();
  const height = page.viewportSize()!.height;
  return { top: header ? header.y + header.height : 0, bottom: bar ? bar.y : height };
}

/** `locator` is entirely inside the visible band (by position, not only "in viewport"). */
async function expectInBand(page: Page, locator: Locator, what: string): Promise<void> {
  const band = await visibleBand(page);
  const box = await locator.boundingBox();
  expect(box, what).not.toBeNull();
  expect(box!.y, `${what}: top under the app header`).toBeGreaterThanOrEqual(band.top);
  expect(box!.y + box!.height, `${what}: bottom above the bottom bar`).toBeLessThanOrEqual(band.bottom);
}

test.afterEach(async ({ request, specData }) => {
  await removeOwnRecipes(request, specData.weeks[0]!);
});

test('@flow la riga delle voglie aperta resta corta con un ricettario ricco', async ({ page, request, specData, captureScreenshot }) => {
  const monday = specData.weeks[0]!;
  await setUp(request, monday);
  await setToday(page, monday);
  await openApp(page, '/');
  await navigateByLink(page, page.getByRole('link', { name: t('common:nav.plan'), exact: true }), '/plan');

  const propose = page.getByRole('button', { name: t('plan:proposals.propose') });
  const repeat = page.getByRole('button', { name: t('plan:repeat.open') });
  const row = page.getByTestId('wishes-row');
  const toggle = row.getByRole('button', { name: new RegExp(`^${t('wishes:title')}`) });
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-expanded', 'true');
  // More tags than chips: the others are behind "Altri"; the chosen one is a chip too.
  const tags = row.getByRole('list', { name: t('wishes:tags.label') });
  await expect(row.getByRole('button', { name: MORE_TAGS })).toHaveAttribute('aria-expanded', 'false');
  await expect(tags.getByRole('button', { name: WISH_TAG, exact: true })).toHaveAttribute('aria-pressed', 'true');
  await expect(tags.getByRole('button', { name: RICH_TAGS.at(-2)!, exact: true })).toHaveCount(0);

  // A tap on the ingredient field: the page does not scroll, the actions stay in view.
  const field = row.getByRole('searchbox', { name: t('wishes:ingredients.add') });
  await field.click();
  await expect(field).toBeFocused();
  expect(await page.evaluate(() => window.scrollY), 'the page scrolled').toBe(0);
  await expectInBand(page, field, 'ingredient field');
  await expectInBand(page, propose, 'Proponimi');
  await expectInBand(page, repeat, 'Ripeti una settimana');
  await captureScreenshot('plan-wishes-rich');

  // A search and one tap on a result (it opens under the field): still no scrolling.
  await field.fill('zucch');
  const result = row
    .getByRole('list', { name: t('wishes:ingredients.results') })
    .getByRole('button', { name: 'Zucchina', exact: true });
  await expectInBand(page, result, 'search result');
  await result.click();
  await expect(row.getByRole('button', { name: t('wishes:remove', { name: 'Zucchina' }) })).toBeVisible();
  expect(await page.evaluate(() => window.scrollY), 'the page scrolled').toBe(0);
  await expectInBand(page, propose, 'Proponimi');
  await expectInBand(page, repeat, 'Ripeti una settimana');

  // With the field empty the disabled "add" button has a name of its own, not «» (FIX-24).
  await expect(field).toHaveValue('');
  await expect(row.getByRole('button', { name: t('wishes:ingredients.addButton'), exact: true })).toBeDisabled();

  // "Altri" open, every tag of the recipe book (FIX-24): the tags must not push the field
  // and the actions off the screen either. Without FIX-24 they wrap (about 300 px with
  // 16 tags) and the field ends under the bottom bar.
  await row.getByRole('button', { name: MORE_TAGS }).click();
  await expect(row.getByRole('button', { name: t('wishes:tags.less') })).toHaveAttribute('aria-expanded', 'true');
  expect(await tags.getByRole('listitem').count()).toBeGreaterThanOrEqual(RICH_TAGS.length);
  await field.blur();
  await field.click();
  await expect(field).toBeFocused();
  expect(await page.evaluate(() => window.scrollY), 'the page scrolled').toBe(0);
  await expectInBand(page, field, 'ingredient field, "Altri" open');
  await expectInBand(page, propose, 'Proponimi, "Altri" open');
  await expectInBand(page, repeat, 'Ripeti una settimana, "Altri" open');
  await captureScreenshot('plan-wishes-rich-all-tags');

  // A tag far down the open list is still one tap away (the list scrolls, not the page).
  const far = tags.getByRole('button', { name: RICH_TAGS.at(-2)!, exact: true });
  await far.click();
  await expect(far).toHaveAttribute('aria-pressed', 'true');
  expect(await page.evaluate(() => window.scrollY), 'the page scrolled').toBe(0);
  await expectInBand(page, far, 'tag far down the open list');
  await expectInBand(page, field, 'ingredient field after a tag');
  await expectNoReload(page);
});
