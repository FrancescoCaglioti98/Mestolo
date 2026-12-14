/**
 * Bring! (T43) and the list without network (§4.13) — step 13 of the acceptance test
 * (PIANO.md §6), against the real backend with the **fake Bring! account** (the second
 * app server of `scripts/e2e_server.py`, `MESTOLO_BRING_CLIENT=fake`: lists "Casa", which
 * receives, and "Non risponde", which fails like an unreachable Bring!). The real Bring!
 * is never called. Client-side navigation only, after `openApp`.
 *
 * - "Invia a Bring!" is on the Spesa page with the line under it; with two lists and none
 *   chosen it asks to choose one; the list chosen in the settings menu receives the items;
 * - an error of Bring! is a message and the list keeps working (a tick still works);
 * - without network the last list stays readable, with a notice, and every change is
 *   disabled until the network is back.
 *
 * Without credentials there is no button: `e2e/shell.spec.ts` and `smoke.spec.ts` run on
 * the main server, which has none (`bring_available: false`).
 */
import type { APIRequestContext, Locator, Page } from '@playwright/test';

import { addDays } from './support/data-registry';
import { setToday } from './support/clock';
import { BRING_APP_URL } from './support/env';
import { t } from './support/i18n';
import { navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';
import { toast } from './support/toast';

const RECIPE = 'E2E T43 Frittata di zucchine';
const SOAP = 'E2E T43 detersivo';
const DEFAULT_SETTINGS = { household_size: 1, language: 'it', bring_list: null };

test.use({ baseURL: BRING_APP_URL });

type Section = 'shopping' | 'plan';
const PATHS: Record<Section, string> = { shopping: '/shopping', plan: '/plan' };

async function goTo(page: Page, section: Section): Promise<void> {
  await navigateByLink(page, page.getByRole('link', { name: t(`common:nav.${section}`), exact: true }), PATHS[section]);
}

async function planRecipe(request: APIRequestContext, monday: string): Promise<void> {
  const created = await request.post(`/api/recipes?today=${monday}`, {
    data: { title: RECIPE, category: 'other', servings: 1, ingredients_text: '300 g di zucchine\n4 uova\n30 g di pangrattato' },
  });
  expect(created.status()).toBe(201);
  const recipeId = ((await created.json()) as { id: number }).id;
  const plan = await request.get(`/api/plan?today=${monday}&week=${monday}`);
  const { slots } = (await plan.json()) as { slots: { id: number; date: string; meal: string }[] };
  const wednesday = addDays(monday, 2);
  const dinner = slots.find((slot) => slot.date === wednesday && slot.meal === 'dinner')!.id;
  const patched = await request.patch(`/api/plan/slots/${dinner}?today=${monday}`, {
    data: { recipe_id: recipeId, people: 1, servings: 1 },
  });
  expect(patched.status()).toBe(200);
  const manual = await request.post(`/api/shopping/manual?today=${monday}`, { data: { label: SOAP } });
  expect(manual.status()).toBe(201);
}

function sendButton(page: Page): Locator {
  return page.getByRole('button', { name: t('bring:send.action') });
}

function produce(page: Page): Locator {
  return page.getByRole('list', { name: t('shopping:toBuy.label', { aisle: t('shopping:aisles.produce') }) });
}

async function chooseList(page: Page, name: string, screenshot?: () => Promise<unknown>): Promise<void> {
  await page.getByRole('button', { name: t('settings:menu.open'), exact: true }).click();
  const sheet = page.getByRole('dialog', { name: t('settings:menu.title') });
  const lists = sheet.getByRole('group', { name: t('settings:bring.label') });
  await lists.getByRole('button', { name, exact: true }).click();
  await expect(lists.getByRole('button', { name, exact: true })).toHaveAttribute('aria-pressed', 'true');
  if (screenshot) await screenshot();
  await sheet.getByRole('button', { name: t('common:actions.close') }).click();
  await expect(sheet).toBeHidden();
}

async function dismissToasts(page: Page): Promise<void> {
  const region = page.getByRole('region', { name: t('common:toast.viewport').replace('{hotkey}', 'F8') });
  const close = region.getByRole('button', { name: t('common:actions.close') });
  while ((await close.count()) > 0) await close.first().click();
}

test.describe('Bring! e senza rete', () => {
  test.afterEach(async ({ request }) => {
    await request.patch('/api/settings', { data: DEFAULT_SETTINGS });
  });

  test('@flow "Invia a Bring!" con il client finto; un errore non rompe la lista; senza rete resta leggibile', async ({
    page,
    context,
    request,
    specData,
    captureScreenshot,
  }) => {
    test.setTimeout(90_000);
    const monday = specData.weeks[0]!;
    await planRecipe(request, monday);
    await setToday(page, monday);
    await openApp(page, '/');
    await goTo(page, 'shopping');

    // The button and the line under it, in view without scrolling, with the list.
    await expect(produce(page).locator('[data-item="zucchini"]')).toBeVisible();
    await expect(sendButton(page)).toBeInViewport();
    await expect(page.getByText(t('bring:send.oneWay'))).toBeInViewport();
    await expect(page.getByRole('list', { name: t('shopping:check.label') })).toBeInViewport();

    // Two lists in the account and none chosen: it asks to choose (nothing is sent).
    await sendButton(page).click();
    await expect(toast(page, t('bring:errors.bring_list_not_chosen'))).toBeVisible();

    // Chosen in the settings menu: "Casa" receives every item to buy (Controlla included).
    await dismissToasts(page);
    await chooseList(page, 'Casa', () => captureScreenshot('bring-settings'));
    const sent = page.waitForResponse((r) => r.url().includes('/api/bring/send'));
    await sendButton(page).click();
    const body = (await (await sent).request().postDataJSON()) as { items: { key: string; spec: string }[] };
    const keys = body.items.map((item) => item.key);
    // To buy (zucchine, uova, the manual item) and "Controlla" without an answer (pangrattato).
    expect(keys).toEqual(expect.arrayContaining(['zucchini', 'egg', 'breadcrumbs', 'e2e t43 detersivo']));
    await expect(
      page.getByRole('list', { name: t('shopping:check.label') }).locator('[data-item="breadcrumbs"]'),
    ).toBeVisible();
    // With the quantity shown on the page ("circa 300 g").
    const zucchiniQuantity = await produce(page).locator('[data-item="zucchini"]').getByText(/300/).innerText();
    expect(body.items.find((item) => item.key === 'zucchini')!.spec).toBe(zucchiniQuantity);
    await expect(toast(page, t('bring:send.done_other', { count: keys.length, list: 'Casa' }))).toBeVisible();
    await dismissToasts(page);
    await captureScreenshot('bring-send');
    await page.setViewportSize({ width: 1440, height: 900 });
    await captureScreenshot('bring-send', { project: 'desktop' });
    await page.setViewportSize({ width: 390, height: 844 });

    // A Bring! that does not answer: a clear message, the list in Mestolo keeps working.
    await chooseList(page, 'Non risponde');
    await sendButton(page).click();
    await expect(toast(page, t('bring:errors.bring_failed.network'))).toBeVisible();
    await expect(produce(page).locator('[data-item="zucchini"]')).toBeVisible();
    await produce(page).getByRole('button', { name: t('shopping:tick.action', { name: 'Zucchina' }) }).click();
    await expect(page.getByRole('list', { name: t('shopping:cart.label') }).locator('[data-item="zucchini"]')).toBeVisible();
    await dismissToasts(page);

    // Without network: the last list stays readable, with a notice; nothing can change.
    await context.setOffline(true);
    const notice = page.getByText(t('shopping:offline'));
    await expect(notice).toBeVisible();
    await goTo(page, 'plan');
    await goTo(page, 'shopping');
    await expect(notice).toBeVisible();
    await expect(page.locator('[data-item="egg"]')).toBeVisible();
    await expect(sendButton(page)).toBeDisabled();
    await expect(page.getByRole('textbox', { name: t('shopping:add.label') })).toBeDisabled();
    await expect(page.getByRole('button', { name: t('shopping:bulk.open') })).toBeDisabled();
    await captureScreenshot('shopping-offline');
    await context.setOffline(false);
    await expect(notice).toBeHidden();
    await expect(sendButton(page)).toBeEnabled();
  });
});
