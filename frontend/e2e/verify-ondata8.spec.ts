/**
 * Wave-8 verifier (CLAUDE.md, "Verifica di fine ondata"): T43 acceptance criterion "il
 * pulsante non c'è senza credenziali" (PIANO.md §4.12) on the Spesa page, against the real
 * backend of the E2E run (no Bring! credentials), with client-side navigation only.
 *
 * `SendToBring.test.tsx` proves it against a mocked fetch only, and `SendToBring` also
 * hides itself when nothing is to buy: here the list has an item to buy, so the button can
 * only be missing because Bring! is not configured.
 */
import type { APIRequestContext } from '@playwright/test';

import { setToday } from './support/clock';
import { t } from './support/i18n';
import { expectNoReload, navigateByLink, openApp } from './support/navigation';
import { expect, test } from './support/test';

const RECIPE = 'E2E V8 Minestra senza Bring';
const LINE = 'E2E V8 radice della verifica';

async function planDinner(request: APIRequestContext, monday: string): Promise<void> {
  const recipe = await request.post(`/api/recipes?today=${monday}`, {
    data: { title: RECIPE, category: 'other', servings: 2, ingredients_text: `1 ${LINE}` },
  });
  expect(recipe.status()).toBe(201);
  const recipeId = ((await recipe.json()) as { id: number }).id;
  const plan = await request.get(`/api/plan?today=${monday}&week=${monday}`);
  const { slots } = (await plan.json()) as { slots: { id: number; date: string; meal: string }[] };
  const dinner = slots.find((slot) => slot.date === monday && slot.meal === 'dinner')!.id;
  const planned = await request.patch(`/api/plan/slots/${dinner}?today=${monday}`, {
    data: { recipe_id: recipeId, people: 2, servings: 2, skipped: false },
  });
  expect(planned.status()).toBe(200);
}

test('senza credenziali Bring! la Spesa non ha "Invia a Bring!" né la sua riga', async ({
  page,
  request,
  specData,
}) => {
  const monday = specData.weeks[0]!;
  const settings = (await (await request.get('/api/settings')).json()) as { bring_available: boolean };
  expect(settings.bring_available).toBe(false);
  await planDinner(request, monday);

  await setToday(page, monday, '10:00');
  await openApp(page, '/');
  await navigateByLink(page, page.getByRole('link', { name: t('common:nav.shopping'), exact: true }), '/shopping');
  // Something to buy: the button would be there with credentials.
  await expect(page.getByText(LINE, { exact: false }).first()).toBeVisible();
  await expect(page.getByRole('button', { name: t('shopping:bulk.open') })).toBeVisible();
  await expect(page.getByRole('button', { name: t('bring:send.action') })).toHaveCount(0);
  await expect(page.getByText(t('bring:send.oneWay'))).toHaveCount(0);
  await expectNoReload(page);
});
