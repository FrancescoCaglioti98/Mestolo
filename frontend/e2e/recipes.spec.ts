/**
 * Recipe book (T11) against the real backend — UI part of steps 1 and 2 of the
 * acceptance test (PIANO.md §6):
 *
 * 1. a recipe written by hand with sections, category and tags (pasted ingredients,
 *    live preview, correction of an unrecognized line, photo), found again by
 *    searching an ingredient; the recipe page shows photo, times and the quick
 *    actions without scrolling at 390×844 (and 1440×900);
 * 2. the quick filters (favourites, to try, quick) and the deletion with its
 *    confirmation, all with client-side navigation (the cache must follow);
 *    the search field follows the URL (the "Ricette" link, back/forward: FIX-10).
 *
 * Names, tags and the alias ("zucchinette") belong to this spec (data-registry.ts).
 */
import type { APIRequestContext, Locator, Page } from '@playwright/test';

import { t } from './support/i18n';
import { pngImage } from './support/image';
import { expectNoReload, navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';
import { toast } from './support/toast';

const TART = 'E2E T11 Torta di zucchine a strati';
const SALAD = 'E2E T11 Insalata lampo';
const ROAST = 'E2E T11 Arrosto della domenica';
const TAG = 'e2e-t11';

const TART_INGREDIENTS = [
  '## Per la base',
  '250 g di farina',
  '100 ml di acqua',
  'Per il ripieno:',
  '3 zucchine',
  '2 uova',
  '200 g di zucchinette',
  'sale q.b.',
].join('\n');

const TART_STEPS = [
  'Base:',
  'Impastate farina e acqua per 5 minuti.',
  'Stendete la pasta nella teglia.',
  'Ripieno:',
  'Tagliate le zucchine e sbattete le uova.',
  'Infornate a 180° per 30 minuti.',
].join('\n');

/** The client's local date, as the app sends it (`?today=`). */
function today(): string {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

/** Delete the recipes of this spec left by an earlier test (the database is shared). */
async function removeOwnRecipes(request: APIRequestContext): Promise<void> {
  const response = await request.get(`/api/recipes?today=${today()}&q=${encodeURIComponent('E2E T11')}`);
  expect(response.status()).toBe(200);
  const { items } = (await response.json()) as { items: { id: number; title: string }[] };
  for (const item of items.filter((recipe) => [TART, SALAD, ROAST].includes(recipe.title))) {
    expect((await request.delete(`/api/recipes/${item.id}?today=${today()}`)).status()).toBe(204);
  }
}

async function createRecipe(request: APIRequestContext, body: Record<string, unknown>): Promise<number> {
  const response = await request.post(`/api/recipes?today=${today()}`, { data: body });
  expect(response.status()).toBe(201);
  return ((await response.json()) as { id: number }).id;
}

function resultLink(page: Page, title: string): Locator {
  return page.getByRole('list', { name: t('recipes:list.results') }).getByRole('link').filter({ hasText: title });
}

function filterChip(page: Page, key: string): Locator {
  return page
    .getByRole('group', { name: t('recipes:filters.label') })
    .getByRole('button', { name: t(`recipes:filters.${key}`), exact: true });
}

test.describe('ricettario', () => {
  test.beforeEach(async ({ request }) => {
    await removeOwnRecipes(request);
  });

  test('@flow crea una ricetta con sezioni incollando gli ingredienti, cercala per ingrediente', async ({
    page,
    request,
    captureScreenshot,
  }) => {
    test.setTimeout(90_000);
    // A recipe without zucchine: the search must leave it out.
    await createRecipe(request, { title: SALAD, category: 'side_dish', servings: 2, ingredients_text: '1 lattuga' });

    await openApp(page, '/');
    await navigateByLink(page, page.getByRole('link', { name: t('common:nav.recipes'), exact: true }), '/recipes');
    await navigateByLink(page, page.getByRole('link', { name: t('recipes:new'), exact: true }), '/recipes/new');
    await expect(page.getByRole('heading', { level: 1, name: t('recipes:editor.newTitle') })).toBeVisible();

    // --- the editor: title, category, tags, times, difficulty, photo
    await page.getByLabel(t('recipes:editor.title'), { exact: true }).fill(TART);
    await page
      .getByRole('group', { name: t('recipes:editor.category') })
      .getByRole('button', { name: t('recipes:categories.main_course') })
      .click();
    const tagField = page.getByRole('textbox', { name: t('recipes:editor.tagInput') });
    await tagField.fill('Torte salate');
    await tagField.press('Enter');
    await tagField.fill(TAG);
    await page.getByRole('button', { name: t('recipes:editor.addTag') }).click();
    await expect(page.getByRole('button', { name: t('recipes:editor.removeTag', { tag: 'torte salate' }) })).toBeVisible();
    await expect(page.getByRole('button', { name: t('recipes:editor.removeTag', { tag: TAG }) })).toBeVisible();
    await page.getByLabel(t('recipes:editor.prep')).fill('15');
    await page.getByLabel(t('recipes:editor.cook')).fill('30');
    await page
      .getByRole('group', { name: t('recipes:editor.difficulty') })
      .getByRole('button', { name: t('recipes:difficulty.easy') })
      .click();
    await page
      .getByLabel(t('recipes:editor.choosePhoto'))
      .setInputFiles({ name: 'torta.png', mimeType: 'image/png', buffer: pngImage(640, 360) });
    await expect(page.getByRole('img', { name: t('recipes:editor.photoPreview') })).toBeVisible();

    // --- pasted ingredients with sections: live preview line by line
    await page.getByLabel(t('recipes:editor.ingredients'), { exact: true }).fill(TART_INGREDIENTS);
    const preview = page.getByRole('region', { name: t('recipes:editor.preview') });
    await expect(preview.getByRole('heading', { level: 3, name: 'Per la base' })).toBeVisible();
    await expect(preview.getByRole('heading', { level: 3, name: 'Per il ripieno' })).toBeVisible();
    const correct = (line: string) =>
      preview.getByRole('button', { name: t('recipes:editor.correct', { line }), exact: true });
    await expect(correct('3 zucchine')).toHaveText('zucchina');
    await expect(correct('250 g di farina')).toHaveText('farina 00');
    await expect(preview.getByText('250 g', { exact: true })).toBeVisible();
    await expect(correct('200 g di zucchinette')).toHaveText(t('recipes:editor.unrecognized'));

    // --- correction of the recognition: the unrecognized line becomes "zucchina"
    await correct('200 g di zucchinette').click();
    const sheet = page.getByRole('dialog', { name: t('recipes:correct.title', { line: '200 g di zucchinette' }) });
    await sheet.getByRole('searchbox', { name: t('recipes:correct.search') }).fill('zucchin');
    await sheet.getByRole('button', { name: 'zucchina', exact: true }).click();
    await expect(toast(page, t('recipes:correct.saved'))).toBeVisible();
    await expect(sheet).toBeHidden();
    await expect(correct('200 g di zucchinette')).toHaveText('zucchina');

    await page.getByLabel(t('recipes:editor.steps'), { exact: true }).fill(TART_STEPS);
    await captureScreenshot('recipe-editor-preview');
    await page.evaluate(() => window.scrollTo(0, 0));
    await captureScreenshot('recipe-editor');
    await page.setViewportSize({ width: 1440, height: 900 });
    await captureScreenshot('recipe-editor', { project: 'desktop' });
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole('button', { name: t('recipes:editor.save') }).click();

    // --- the recipe page: photo, times and quick actions without scrolling
    await expect(page).toHaveURL(/\/recipes\/\d+$/);
    await expect(toast(page, t('recipes:editor.saved'))).toBeVisible();
    await expect(page.getByRole('heading', { level: 1, name: TART })).toBeInViewport();
    const photo = page.getByRole('img', { name: t('recipes:detail.photoAlt', { title: TART }) });
    await expect(photo).toBeInViewport({ ratio: 1 });
    await expect(page.getByText(t('recipes:time.minutes', { minutes: 45 }), { exact: true })).toBeInViewport();
    await expect(page.getByText(t('common:servings.count_other', { count: 2 }), { exact: true }).first()).toBeInViewport();
    await expect(page.getByText(t('recipes:difficulty.easy'), { exact: true })).toBeInViewport();
    const actions = page.getByRole('group', { name: t('recipes:detail.actions') });
    await expect(actions).toBeInViewport({ ratio: 1 });
    await expect(actions.getByRole('button', { name: t('recipes:detail.favorite') })).toBeInViewport();
    await expect(page.getByText(t('recipes:categories.main_course'), { exact: true })).toBeVisible();
    await expect(page.getByText(TAG, { exact: true })).toBeVisible();
    await captureScreenshot('recipe-detail');

    // Steps by section: collapsible blocks, numbering restarting, durations and temperatures in evidence.
    const filling = page.locator('details').filter({ has: page.locator('summary', { hasText: 'Ripieno' }) });
    const base = page.locator('details').filter({ has: page.locator('summary', { hasText: 'Base' }) });
    await expect(base.getByRole('listitem')).toHaveCount(2);
    await expect(filling.getByRole('listitem')).toHaveCount(2);
    await expect(filling.getByRole('listitem').first().locator('span[aria-hidden]')).toHaveText('1');
    await expect(filling.locator('[data-highlight="temperature"]')).toHaveText('180°');
    await expect(filling.locator('[data-highlight="duration"]')).toHaveText('30 minuti');
    await base.locator('summary').click();
    await expect(base.getByText('Stendete la pasta nella teglia.')).toBeHidden();
    await expect(filling.getByText('Tagliate le zucchine e sbattete le uova.')).toBeVisible();

    // Servings "− N +": quantities from the server, note on the steps.
    const flour = page.getByRole('listitem').filter({ hasText: 'di farina' });
    await expect(flour).toHaveText('250 g di farina');
    await page.getByRole('button', { name: t('common:servings.increase') }).click();
    await expect(page.getByRole('group', { name: t('common:servings.label') })).toContainText(
      t('common:servings.count_other', { count: 3 }),
    );
    await expect(flour).toHaveText('380 g di farina');
    await expect(page.getByRole('note')).toHaveText(t('recipes:detail.stepsServingsNote_other', { count: 2 }));

    // Favourite in one tap, saved.
    const favorite = actions.getByRole('button', { name: t('recipes:detail.favorite') });
    await favorite.click();
    await expect(favorite).toHaveAttribute('aria-pressed', 'true');

    await page.setViewportSize({ width: 1440, height: 900 });
    await expect(actions).toBeInViewport({ ratio: 1 });
    await expect(photo).toBeInViewport({ ratio: 1 });
    await captureScreenshot('recipe-detail', { project: 'desktop' });
    await page.setViewportSize({ width: 390, height: 844 });

    // --- search by ingredient from the list (client-side navigation: cache refreshed)
    await navigateByLink(page, page.getByRole('link', { name: t('recipes:detail.back'), exact: true }), '/recipes');
    await page.getByRole('searchbox', { name: t('recipes:search.label') }).fill('zucchine');
    await expect(page).toHaveURL(/\/recipes\?q=zucchine$/);
    await expect(resultLink(page, TART)).toBeVisible();
    await expect(resultLink(page, TART).getByText(t('recipes:badges.favorite'))).toBeAttached();
    await expect(resultLink(page, SALAD)).toHaveCount(0);
    await captureScreenshot('recipe-list-search');

    // Back on the recipe and in the editor: the saved texts come back with their sections.
    await navigateByLink(page, resultLink(page, TART), /\/recipes\/\d+$/);
    await navigateByLink(page, page.getByRole('link', { name: t('recipes:detail.edit') }), /\/recipes\/\d+\/edit$/);
    await expect(page.getByLabel(t('recipes:editor.ingredients'), { exact: true })).toHaveValue(TART_INGREDIENTS.replace('Per il ripieno:', '## Per il ripieno'));
    await expect(page.getByRole('button', { name: t('recipes:editor.removeTag', { tag: TAG }) })).toBeVisible();
  });

  test('@flow filtri rapidi (preferite, da provare, veloci) ed eliminazione con conferma', async ({
    page,
    request,
    captureScreenshot,
  }) => {
    test.setTimeout(60_000);
    const saladId = await createRecipe(request, {
      title: SALAD,
      category: 'side_dish',
      tags: [TAG],
      servings: 2,
      prep_min: 10,
      ingredients_text: '1 lattuga\n2 pomodori',
    });
    expect((await request.patch(`/api/recipes/${saladId}?today=${today()}`, { data: { to_try: true } })).status()).toBe(200);
    const roastId = await createRecipe(request, {
      title: ROAST,
      category: 'main_course',
      tags: [TAG],
      servings: 4,
      prep_min: 20,
      cook_min: 100,
      ingredients_text: '1 kg di arista di maiale',
    });
    expect((await request.patch(`/api/recipes/${roastId}?today=${today()}`, { data: { is_favorite: true } })).status()).toBe(200);

    await openApp(page, '/');
    await navigateByLink(page, page.getByRole('link', { name: t('common:nav.recipes'), exact: true }), '/recipes');
    await expect(resultLink(page, SALAD)).toBeVisible();
    await expect(resultLink(page, ROAST)).toBeVisible();

    await filterChip(page, 'favorite').click();
    await expect(filterChip(page, 'favorite')).toHaveAttribute('aria-pressed', 'true');
    await expect(page).toHaveURL(/favorite=1/);
    await expect(resultLink(page, ROAST)).toBeVisible();
    await expect(resultLink(page, SALAD)).toHaveCount(0);
    await filterChip(page, 'favorite').click();

    await filterChip(page, 'to_try').click();
    await expect(resultLink(page, SALAD)).toBeVisible();
    await expect(resultLink(page, ROAST)).toHaveCount(0);
    await filterChip(page, 'to_try').click();

    await filterChip(page, 'quick').click();
    await expect(resultLink(page, SALAD)).toBeVisible();
    await expect(resultLink(page, ROAST)).toHaveCount(0);
    await captureScreenshot('recipe-list-filters');

    // A category and a search that find nothing: an empty state with a way out.
    await page.getByRole('searchbox', { name: t('recipes:search.label') }).fill('E2E T11 nessuna ricetta così');
    await expect(page.getByRole('heading', { name: t('recipes:noResults.title') })).toBeVisible();
    await page.getByRole('button', { name: t('recipes:filters.clear') }).click();
    await expect(page).toHaveURL(/\/recipes$/);
    await expect(resultLink(page, ROAST)).toBeVisible();

    // Delete with a confirmation that says how many planned meals become empty.
    await navigateByLink(page, resultLink(page, SALAD), `/recipes/${saladId}`);
    await expect(page.getByText(t('recipes:badges.to_try'), { exact: true })).toBeVisible();
    await page.getByRole('button', { name: t('recipes:detail.more') }).click();
    const more = page.getByRole('dialog', { name: t('recipes:detail.more') });
    await expect(more.getByRole('button', { name: t('recipes:detail.unmarkToTry') })).toBeVisible();
    await more.getByRole('button', { name: t('recipes:detail.delete') }).click();
    const confirm = page.getByRole('dialog', { name: t('recipes:delete.title', { title: SALAD }) });
    await expect(confirm).toContainText(t('recipes:delete.noFutureMeals'));
    await captureScreenshot('recipe-delete');
    await confirm.getByRole('button', { name: t('recipes:delete.confirm'), exact: true }).click();
    await expect(page).toHaveURL(/\/recipes$/);
    await expect(toast(page, t('recipes:delete.done'))).toBeVisible();
    await expect(resultLink(page, ROAST)).toBeVisible();
    await expect(resultLink(page, SALAD)).toHaveCount(0);
  });
  test('@flow la casella di ricerca segue l\'URL: link "Ricette", indietro e avanti', async ({ page, request }) => {
    await createRecipe(request, { title: TART, category: 'main_course', servings: 4, ingredients_text: '3 zucchine' });
    await createRecipe(request, { title: SALAD, category: 'side_dish', servings: 2, ingredients_text: '1 lattuga' });
    const recipesLink = page.getByRole('link', { name: t('common:nav.recipes'), exact: true });
    const search = page.getByRole('searchbox', { name: t('recipes:search.label') });

    await openApp(page, '/');
    await navigateByLink(page, recipesLink, '/recipes');
    await search.fill('zucchine');
    await expect(page).toHaveURL(/\/recipes\?q=zucchine$/);
    await expect(resultLink(page, TART)).toBeVisible();
    await expect(resultLink(page, SALAD)).toHaveCount(0);

    // "Ricette" in the bar: every recipe and an empty field.
    await navigateByLink(page, recipesLink, /^\/recipes$/);
    await expect(search).toHaveValue('');
    await expect(resultLink(page, TART)).toBeVisible();
    await expect(resultLink(page, SALAD)).toBeVisible();

    // The same word again searches again.
    await search.fill('zucchine');
    await expect(page).toHaveURL(/\/recipes\?q=zucchine$/);
    await expect(resultLink(page, TART)).toBeVisible();
    await expect(resultLink(page, SALAD)).toHaveCount(0);

    // Back and forward of the browser: the field follows the URL, the search is not written back.
    await navigateByLink(page, recipesLink, /^\/recipes$/);
    await expect(resultLink(page, SALAD)).toBeVisible();
    await page.goBack();
    await expect(page).toHaveURL(/\/recipes\?q=zucchine$/);
    await expect(search).toHaveValue('zucchine');
    await expect(resultLink(page, SALAD)).toHaveCount(0);
    await expect(resultLink(page, TART)).toBeVisible();
    await page.goForward();
    await expect(page).toHaveURL(/\/recipes$/);
    await expect(search).toHaveValue('');
    await expect(resultLink(page, SALAD)).toBeVisible();
    await expect(resultLink(page, TART)).toBeVisible();
    await expectNoReload(page);
  });
});
