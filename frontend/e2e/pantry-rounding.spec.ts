/**
 * FIX-20 (PIANO.md §4.8 "nel dubbio stimare meno, mai di più"): the pantry page never
 * shows more than the estimate. The server rounds the estimate **down** to the readable
 * steps (broth 425 ml → "circa 420 ml", not 430 ml); a positive estimate below the first
 * step is "meno di ½", never 0. Against the real backend, with client-side navigation.
 */
import type { APIRequestContext, Locator, Page } from '@playwright/test';

import { setToday } from './support/clock';
import { t } from './support/i18n';
import { expectNoReload, navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';

type Tab = 'fresh' | 'stock' | 'long_life';

async function add(
  request: APIRequestContext,
  today: string,
  ingredientId: string,
  quantity: { amount: number; unit: string },
): Promise<Tab> {
  const response = await request.post(`/api/pantry/products?today=${today}`, {
    data: { ingredient_id: ingredientId, quantity },
  });
  expect(response.status()).toBe(201);
  const item = (await response.json()) as { amount: number; tab: Tab };
  expect(item.amount).toBeCloseTo(quantity.amount);
  return item.tab;
}

async function row(page: Page, tab: Tab, name: string): Promise<Locator> {
  await page.getByRole('tab', { name: new RegExp(`^${t(`pantry:tabs.${tab}`)}`) }).click();
  return page
    .getByRole('list', { name: t('pantry:list.label', { tab: t(`pantry:tabs.${tab}`) }) })
    .getByRole('button')
    .filter({ hasText: name });
}

test('@flow la dispensa mostra la stima arrotondata per difetto, mai di più', async ({
  page,
  request,
  specData,
}) => {
  const monday = specData.weeks[0]!;
  const brothTab = await add(request, monday, 'vegetable_broth', { amount: 425, unit: 'ml' });
  const aniseTab = await add(request, monday, 'star_anise', { amount: 0.3, unit: 'piece' });
  await setToday(page, monday);
  await openApp(page, '/');
  await navigateByLink(
    page,
    page.getByRole('link', { name: t('common:nav.pantry'), exact: true }),
    '/pantry',
  );

  const broth = await row(page, brothTab, 'Brodo vegetale');
  await expect(broth).toContainText(t('pantry:about', { quantity: '420 ml' }));
  await expect(broth).not.toContainText('430');

  // 0.3 of a star anise: not "circa ½" (more than there is), not "0" (looks finished).
  const anise = await row(page, aniseTab, 'Anice stellato');
  await expect(anise).toContainText(t('pantry:below', { quantity: '½' }));
  await anise.click();
  const sheet = page.getByRole('dialog', { name: 'Anice stellato' });
  await expect(sheet).toContainText(t('pantry:below', { quantity: '½' }));
  await expectNoReload(page);
});
