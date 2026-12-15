/**
 * Import from a link (T12) against the real backend — UI part of step 1 of the
 * acceptance test (PIANO.md §6): "una ricetta importata da link (fixture)".
 *
 * The backend reads the hand-written GialloZafferano fixture page from the fixture
 * server (allowed by the E2E server with MESTOLO_IMPORT_ALLOWED_HOSTS): the editor
 * opens filled (sections, photo numbers removed, downloaded photo), the user picks a
 * category and saves; importing the same link again signals the duplicate without
 * preventing the save; a page without a recipe opens the empty editor with the reason.
 * Client-side navigation from the recipe list.
 *
 * The recipe title and its tags belong to this spec (data-registry.ts).
 */
import type { APIRequestContext, Page } from '@playwright/test';

import { FIXTURE_URL } from './support/env';
import { t } from './support/i18n';
import { navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';
import { toast } from './support/toast';

const TITLE = 'Lasagne alla bolognese';
const BB_TITLE = 'One Pot Chili Mac';
const GZ_PAGE = `${FIXTURE_URL}/import-gz-lasagne.html`;
const BB_PAGE = `${FIXTURE_URL}/import-budgetbytes-chili-mac.html`;
const NO_RECIPE_PAGE = `${FIXTURE_URL}/import-no-recipe.html`;

/** The client's local date, as the app sends it (`?today=`). */
function today(): string {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

/** Delete the recipes of this spec left by an earlier test (the database is shared). */
async function removeOwnRecipes(request: APIRequestContext): Promise<void> {
  for (const title of [TITLE, BB_TITLE]) {
    const response = await request.get(`/api/recipes?today=${today()}&q=${encodeURIComponent(title)}`);
    expect(response.status()).toBe(200);
    const { items } = (await response.json()) as { items: { id: number; title: string }[] };
    for (const item of items.filter((recipe) => recipe.title === title)) {
      expect((await request.delete(`/api/recipes/${item.id}?today=${today()}`)).status()).toBe(204);
    }
  }
}

/** "Importa da link" in the page header of the list (an empty list has one more below). */
function importLink(page: Page) {
  return page.getByRole('link', { name: t('recipeImport:entry') }).first();
}

async function readLink(page: Page, url: string): Promise<void> {
  await page.getByLabel(t('recipeImport:url.label'), { exact: true }).fill(url);
  await page.getByRole('button', { name: t('recipeImport:url.submit') }).click();
}

async function chooseCategoryAndSave(page: Page): Promise<void> {
  await page
    .getByRole('group', { name: t('recipes:editor.category') })
    .getByRole('button', { name: t('recipes:categories.first_course') })
    .click();
  await page.getByRole('button', { name: t('recipes:editor.save') }).click();
  await expect(page).toHaveURL(/\/recipes\/\d+$/);
  await expect(toast(page, t('recipes:editor.saved'))).toBeVisible();
}

test.describe('import da link', () => {
  test.beforeEach(async ({ request }) => {
    await removeOwnRecipes(request);
  });

  test('@flow importa una ricetta da link, doppione segnalato, errore → editor vuoto', async ({
    page,
    captureScreenshot,
  }) => {
    test.setTimeout(90_000);
    await openApp(page, '/');
    await navigateByLink(page, page.getByRole('link', { name: t('common:nav.recipes'), exact: true }), '/recipes');
    await navigateByLink(page, importLink(page), '/recipes/import');
    await expect(page.getByRole('heading', { level: 1, name: t('recipeImport:title') })).toBeVisible();
    await captureScreenshot('recipe-import-link');

    // A text that is not a link: the field says why, nothing is read.
    await readLink(page, 'giallozafferano.it/lasagne');
    await expect(page.getByText(t('recipeImport:invalidUrl.scheme'))).toBeVisible();

    // --- the page is read: the editor opens already filled
    await readLink(page, GZ_PAGE);
    await expect(page.getByText(t('recipeImport:draft.title', { host: '127.0.0.1' }))).toBeVisible();
    await expect(page.getByLabel(t('recipes:editor.title'), { exact: true })).toHaveValue(TITLE);
    const ingredients = page.getByLabel(t('recipes:editor.ingredients'), { exact: true });
    await expect(ingredients).toHaveValue(/^## Per il ragù\n300 g di carne macinata di manzo\n/);
    await expect(ingredients).toHaveValue(/\n## Per la besciamella\n/);
    const steps = page.getByLabel(t('recipes:editor.steps'), { exact: true });
    // The photo numbers of the page ("la cipolla 1 , il sedano 2") are gone.
    await expect(steps).toHaveValue(/^## Ragù\nPer preparare il ragù tritate finemente la cipolla, il sedano e la carota\.\n/);
    await expect(page.getByLabel(t('recipes:editor.prep'))).toHaveValue('60');
    await expect(page.getByLabel(t('recipes:editor.cook'))).toHaveValue('180');
    await expect(page.getByRole('button', { name: t('recipes:editor.removeTag', { tag: 'forno' }) })).toBeVisible();
    await expect(page.getByRole('img', { name: t('recipes:editor.photoPreview') })).toBeVisible();
    const preview = page.getByRole('region', { name: t('recipes:editor.preview') });
    await expect(preview.getByRole('heading', { level: 3, name: 'Per il ragù' })).toBeVisible();
    await captureScreenshot('recipe-import-draft');
    await page.setViewportSize({ width: 1440, height: 900 });
    await captureScreenshot('recipe-import-draft', { project: 'desktop' });
    await page.setViewportSize({ width: 390, height: 844 });

    // Without a category the editor asks for it; then the recipe is saved with its photo.
    await page.getByRole('button', { name: t('recipes:editor.save') }).click();
    await expect(page.getByText(t('recipes:editor.categoryRequired'))).toBeVisible();
    await chooseCategoryAndSave(page);
    const firstUrl = page.url();
    await expect(page.getByRole('heading', { level: 1, name: TITLE })).toBeVisible();
    await expect(page.getByRole('img', { name: t('recipes:detail.photoAlt', { title: TITLE }) })).toBeInViewport();
    await expect(page.locator('details summary', { hasText: 'Besciamella' })).toBeVisible();

    // --- the same link again: the duplicate is signalled, saving stays possible
    await navigateByLink(page, page.getByRole('link', { name: t('recipes:detail.back'), exact: true }), '/recipes');
    await navigateByLink(page, importLink(page), '/recipes/import');
    await readLink(page, GZ_PAGE);
    const duplicate = page.getByRole('alert').filter({ hasText: t('recipeImport:duplicates.title_one') });
    await expect(duplicate).toBeVisible();
    await expect(duplicate.getByRole('link', { name: TITLE })).toHaveAttribute('href', new URL(firstUrl).pathname);
    await captureScreenshot('recipe-import-duplicate');
    await chooseCategoryAndSave(page);
    expect(page.url()).not.toBe(firstUrl);

    // --- a page without a recipe: the empty editor with the reason, never a dead end
    await navigateByLink(page, page.getByRole('link', { name: t('recipes:detail.back'), exact: true }), '/recipes');
    await navigateByLink(page, importLink(page), '/recipes/import');
    await readLink(page, NO_RECIPE_PAGE);
    const failed = page.getByRole('alert').filter({ hasText: t('recipeImport:failed.title') });
    await expect(failed).toContainText(t('recipeImport:failed.no_recipe'));
    await expect(page.getByLabel(t('recipes:editor.title'), { exact: true })).toHaveValue('');
    await expect(page.getByLabel(t('recipes:editor.ingredients'), { exact: true })).toHaveValue('');
    await expect(page.getByRole('button', { name: t('recipes:editor.save') })).toBeVisible();
    await page.evaluate(() => window.scrollTo(0, 0));
    await captureScreenshot('recipe-import-failed');
    await page.getByRole('button', { name: t('recipeImport:restart') }).click();
    await expect(page.getByLabel(t('recipeImport:url.label'), { exact: true })).toBeVisible();
  });

  test('una ricetta americana in tazze e lattine mostra unità e quantità leggibili (FIX-22, FIX-26)', async ({
    page,
    captureScreenshot,
  }) => {
    await openApp(page, '/');
    await navigateByLink(page, page.getByRole('link', { name: t('common:nav.recipes'), exact: true }), '/recipes');
    await navigateByLink(page, importLink(page), '/recipes/import');
    await readLink(page, BB_PAGE);
    await expect(page.getByLabel(t('recipes:editor.title'), { exact: true })).toHaveValue(BB_TITLE);

    // The preview of the parser: a cup of cheddar is "1 tazza", the can is its weight.
    // The US measures converted exactly by the parser are shown rounded like the recipe
    // page (FIX-26): 453,6 g → 450 g, 425,25 g → 430 g, 226,8 g → 230 g.
    const preview = page.getByRole('region', { name: t('recipes:editor.preview') });
    const row = (text: string) => preview.getByRole('listitem').filter({ hasText: text });
    await expect(row('1 cup shredded cheddar')).toContainText('1 tazza');
    await expect(row('1 15oz. can diced tomatoes')).toContainText('430 g');
    await expect(row('1 lb. ground beef')).toContainText('450 g');
    await expect(row('8 oz. elbow macaroni')).toContainText('230 g');
    await expect(row('2 cups beef broth')).toContainText('480 ml');
    await expect(row('1/2 tsp salt')).toContainText('½ cucchiaino');
    await expect(preview).not.toContainText(/453,6|425,25|226,8/);
    await row('1 lb. ground beef').scrollIntoViewIfNeeded();
    await captureScreenshot('recipe-import-us-units');
    await chooseCategoryAndSave(page);

    // The recipe for 3 (it is for 6): half a cup of cheddar, never millilitres.
    for (let i = 0; i < 3; i += 1) {
      await page.getByRole('button', { name: t('common:servings.decrease') }).click();
    }
    const cheddar = page.getByRole('listitem').filter({ hasText: 'shredded cheddar' });
    await expect(cheddar).toHaveText('½ tazza shredded cheddar');
  });
});
