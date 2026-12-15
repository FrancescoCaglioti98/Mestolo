/**
 * Every tag of the recipe book is reachable from the wishes row (FIX-21, T23) against the
 * real backend.
 *
 * The row shows the most used tags only (`MAX_TAG_CHIPS`); with a richer recipe book the
 * others are behind "Altri (N)", which opens the whole list in place and closes it again
 * ("Meno"). The spec owns one recipe (a side dish: Proponimi never proposes it) with
 * `FILLERS.length + 1` tags used once each: same count, so the order is alphabetical and
 * `TARGET` comes after the 13 fillers, beyond the twelfth chip whatever the other specs
 * left in the shared database (the `zz-` prefix keeps them after every other tag used once,
 * and out of the "e2e-" suggestions of the recipe editor). The recipe is deleted after the
 * test: 14 more tags would fill the twelve chips of the other specs' open wishes row and
 * make it taller than 844 px (wishes.spec.ts checks "Ripeti una settimana" stays in view).
 */
import type { APIRequestContext, Page } from '@playwright/test';

import { setToday } from './support/clock';
import { t } from './support/i18n';
import { expectNoReload, navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';

const RECIPE = 'E2E FIX-21 Contorno dai mille tag';
const FILLERS = Array.from({ length: 13 }, (_, index) => `zz-fix21-${String(index + 1).padStart(2, '0')}`);
const TARGET = 'zz-fix21-voglia';

async function ownRecipes(request: APIRequestContext, today: string): Promise<number[]> {
  const found = await request.get(`/api/recipes?${new URLSearchParams({ today, q: RECIPE }).toString()}`);
  const items = ((await found.json()) as { items: { id: number; title: string }[] }).items;
  return items.filter((item) => item.title === RECIPE).map((item) => item.id);
}

async function removeOwnRecipes(request: APIRequestContext, today: string): Promise<void> {
  for (const id of await ownRecipes(request, today)) {
    expect((await request.delete(`/api/recipes/${id}?today=${today}`)).status()).toBe(204);
  }
}

async function setUp(request: APIRequestContext, monday: string): Promise<void> {
  await removeOwnRecipes(request, monday);
  const created = await request.post(`/api/recipes?today=${monday}`, {
    data: { title: RECIPE, category: 'side_dish', tags: [...FILLERS, TARGET], servings: 2, ingredients_text: '1 zucchina' },
  });
  expect(created.status()).toBe(201);
  const reset = await request.put(`/api/wishes?today=${monday}&week=${monday}`, {
    data: { tags: [], words: [], ingredients: [] },
  });
  expect(reset.status()).toBe(200);
}

async function goTo(page: Page, section: 'plan' | 'recipes'): Promise<void> {
  await navigateByLink(page, page.getByRole('link', { name: t(`common:nav.${section}`), exact: true }), `/${section}`);
}

/** "Altri (N)" whatever N is (the other specs' tags count too). */
const MORE = new RegExp(`^${t('wishes:tags.more', { count: '__N__' }).replace(/[()]/g, '\\$&').replace('__N__', '\\d+')}$`);

test.afterEach(async ({ request, specData }) => {
  await removeOwnRecipes(request, specData.weeks[0]!);
});

test('@flow sceglie una voglia tra gli altri tag del ricettario', async ({ page, request, specData, captureScreenshot }) => {
  const monday = specData.weeks[0]!;
  await setUp(request, monday);
  await setToday(page, monday);
  await openApp(page, '/');
  await goTo(page, 'plan');

  const row = page.getByTestId('wishes-row');
  const toggle = row.getByRole('button', { name: new RegExp(`^${t('wishes:title')}`) });
  await toggle.click();
  await expect(toggle).toHaveAttribute('aria-expanded', 'true');
  const tags = row.getByRole('list', { name: t('wishes:tags.label') });
  const chip = (name: string) => tags.getByRole('button', { name, exact: true });

  // Closed list: the most used tags only, the others counted behind "Altri".
  const more = tags.getByRole('button', { name: MORE });
  await expect(more).toHaveAttribute('aria-expanded', 'false');
  await expect(chip(TARGET)).toHaveCount(0);
  await expect(chip(FILLERS.at(-1)!)).toHaveCount(0);
  // The main actions of the plan stay in view at 390×844 with the row open.
  await expect(page.getByRole('button', { name: t('plan:proposals.propose') })).toBeInViewport();
  await expect(page.getByRole('button', { name: t('plan:repeat.open') })).toBeInViewport();
  await captureScreenshot('plan-wishes-tags-closed');

  // "Altri": every tag of the recipe book, in place; one tap picks the one beyond the 12th.
  await more.click();
  const less = tags.getByRole('button', { name: t('wishes:tags.less'), exact: true });
  await expect(less).toHaveAttribute('aria-expanded', 'true');
  for (const tag of [...FILLERS, TARGET]) await expect(chip(tag)).toBeVisible();
  await chip(TARGET).click();
  await expect(chip(TARGET)).toHaveAttribute('aria-pressed', 'true');
  await captureScreenshot('plan-wishes-tags-open');

  // Saved at once.
  await expect
    .poll(async () => {
      const response = await request.get(`/api/wishes?today=${monday}&week=${monday}`);
      return ((await response.json()) as { tags: string[] }).tags;
    })
    .toEqual([TARGET]);

  // "Meno" closes the list again: the chosen tag stays in view (selected), the others hide.
  await less.click();
  await expect(tags.getByRole('button', { name: MORE })).toHaveAttribute('aria-expanded', 'false');
  await expect(chip(TARGET)).toHaveAttribute('aria-pressed', 'true');
  await expect(chip(FILLERS.at(-1)!)).toHaveCount(0);
  await expect(page.getByRole('button', { name: t('plan:proposals.propose') })).toBeInViewport();

  // Away and back with the links of the app: the wish is in the closed row's summary.
  await goTo(page, 'recipes');
  await goTo(page, 'plan');
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  await expect(toggle).toContainText(TARGET);
  await expectNoReload(page);
});
