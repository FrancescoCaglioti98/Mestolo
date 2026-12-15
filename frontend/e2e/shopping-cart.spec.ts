/**
 * FIX-19 (collaudo finale): right after a tick, the "Nel carrello" row answers the very
 * next tap. A notification shown after the tick covered the bottom of the screen for a
 * few seconds, right where the ticked row lands, and swallowed the tap on "Annulla: X"
 * or on its quantity (Playwright: `region Notifiche (F8) subtree intercepts pointer
 * events`).
 *
 * The worst case is reproduced on purpose: a list longer than the screen, scrolled to the
 * end, so the cart row sits right above the bottom bar, where notifications appear. Each
 * tap has a short timeout (well under the 5–8 s a notification stays), so a tap that has
 * to wait for a notification to go away fails instead of passing late. No artificial
 * waits: the test only waits for the row the server sends back.
 */
import type { APIRequestContext, Locator, Page } from '@playwright/test';

import { addDays } from './support/data-registry';
import { setToday } from './support/clock';
import { t } from './support/i18n';
import { expectNoReload, navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';

const RECIPE = 'E2E FIX19 Insalata del carrello';
/** Unrecognized lines (always to buy, "altro" aisle): they only make the list long. */
const FILLERS = Array.from('abcdefghijkl', (letter) => `E2E FIX19 voce ${letter}`);

/** Shorter than any notification (5 s, 8 s with an action): a covered control fails. */
const TAP = { timeout: 2_000 } as const;

function aisleList(page: Page, aisle: string): Locator {
  return page.getByRole('list', { name: t('shopping:toBuy.label', { aisle: t(`shopping:aisles.${aisle}`) }) });
}

function cartList(page: Page): Locator {
  return page.getByRole('list', { name: t('shopping:cart.label') });
}

/** The toasts on screen (`src/components/ui/Toast.tsx`). */
function toasts(page: Page): Locator {
  return page
    .getByRole('region', { name: t('common:toast.viewport').replace('{hotkey}', 'F8') })
    .getByRole('listitem');
}

function row(list: Locator, key: string): Locator {
  return list.locator(`[data-item="${key}"]`);
}

async function planDinner(request: APIRequestContext, monday: string, ingredients: string): Promise<void> {
  const created = await request.post(`/api/recipes?today=${monday}`, {
    data: { title: RECIPE, category: 'other', servings: 1, ingredients_text: ingredients },
  });
  expect(created.status()).toBe(201);
  const recipeId = ((await created.json()) as { id: number }).id;
  const plan = await request.get(`/api/plan?today=${monday}&week=${monday}`);
  const { slots } = (await plan.json()) as { slots: { id: number; date: string; meal: string }[] };
  const wednesday = addDays(monday, 2);
  const dinner = slots.find((slot) => slot.date === wednesday && slot.meal === 'dinner')!.id;
  const planned = await request.patch(`/api/plan/slots/${dinner}?today=${monday}`, {
    data: { recipe_id: recipeId, people: 1, servings: 1 },
  });
  expect(planned.status()).toBe(200);
}

/** The end of the page: the last cart row right above the bottom bar (where notifications appear). */
async function scrollToEnd(page: Page): Promise<void> {
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
}

test('@flow subito dopo la spunta, "Annulla" e la quantità della voce nel carrello rispondono al primo tocco', async ({
  page,
  request,
  specData,
  captureScreenshot,
}) => {
  const monday = specData.weeks[0]!;
  await planDinner(request, monday, ['2 carciofi', '2 cetrioli', ...FILLERS].join('\n'));
  await setToday(page, monday);
  await openApp(page, '/');
  await navigateByLink(page, page.getByRole('link', { name: t('common:nav.shopping'), exact: true }), '/shopping');

  const produce = aisleList(page, 'produce');
  await expect(row(produce, 'artichoke')).toBeVisible();
  await expect(row(produce, 'cucumber')).toBeVisible();
  // The list is longer than the screen: at the end, the cart is right above the bottom bar.
  expect(await page.evaluate(() => document.documentElement.scrollHeight > window.innerHeight)).toBe(true);

  // Tick, then "Annulla" on the cart row at once: the item is back among those to buy.
  await page.getByRole('button', { name: t('shopping:tick.action', { name: 'Carciofo' }) }).click();
  const artichoke = row(cartList(page), 'artichoke');
  await expect(artichoke).toBeVisible();
  // The cart row is the confirmation, with its own "Annulla" (§4.6): no toast on top of it.
  await expect(toasts(page)).toHaveCount(0);
  await scrollToEnd(page);
  await artichoke.getByRole('button', { name: t('shopping:cart.undoItem', { name: 'Carciofo' }) }).click(TAP);
  await expect(row(produce, 'artichoke')).toBeVisible();
  await expect(row(cartList(page), 'artichoke')).toHaveCount(0);

  // Tick, then the quantity of the cart row at once: the sheet opens on the prefilled 2.
  await page.getByRole('button', { name: t('shopping:tick.action', { name: 'Cetriolo' }) }).click();
  const cucumber = row(cartList(page), 'cucumber');
  await expect(cucumber).toContainText('2');
  await scrollToEnd(page);
  await captureScreenshot('shopping-cart-after-tick');
  await cucumber.getByRole('button', { name: t('shopping:cart.edit', { name: 'Cetriolo' }) }).click(TAP);
  const edit = page.getByRole('dialog', { name: `${t('shopping:purchase.title')} Cetriolo` });
  const amount = edit.getByRole('textbox', { name: t('pantry:addSheet.amount') });
  await expect(amount).toHaveValue('2');
  await amount.fill('3');
  await edit.getByRole('button', { name: t('shopping:purchase.save') }).click();
  await expect(edit).toBeHidden();
  await expect(cucumber).toContainText('3');
  await expect(toasts(page)).toHaveCount(0);

  // Right after the change, "Annulla" on the same row: nothing covers it either.
  await scrollToEnd(page);
  await cucumber.getByRole('button', { name: t('shopping:cart.undoItem', { name: 'Cetriolo' }) }).click(TAP);
  await expect(row(produce, 'cucumber')).toBeVisible();
  await expect(row(cartList(page), 'cucumber')).toHaveCount(0);
  await expectNoReload(page);
});
