/**
 * The typical week (PIANO.md §5.3) — step 12 of the acceptance test (§6), T60 and FIX-17.
 *
 * 14 meals, one shop, no guests, a recipe book already filled, a pantry already started.
 * Nothing is built to give a number of items: on its own backend (fake Bring! account,
 * empty database) the spec loads the demo data on the Monday of a warm-up week, plans it
 * with Proponimi and shops with "Ho fatto la spesa" through the API (the premise of §5.3,
 * not counted); the meals are counted in silence and the cards ignored. Then two real weeks
 * follow, one after the other, walked in the browser (phone viewport, client-side navigation
 * only, the browser clock moves the days): the `taps` fixture counts every tap and typing
 * asked by Mestolo; opening the app and the navigation entries are not counted (§5.3; the
 * "next week" arrow of the plan is a link, i.e. navigation). The test fails above 15.
 *
 *   Domenica, pianificazione   Proponimi 1 + "cambia" su due proposte 2 + Accetta tutto 1
 *   Prima della spesa          Controlla prima di uscire: **every** item, one tap each
 *   (con Bring!)               Invia a Bring! 1
 *   Ho fatto la spesa          apri 1 + togli una voce non trovata 1 + Conferma 1
 *   Durante la settimana       card in home, domande: 0 obbligatori (si ignorano)
 *
 * "Controlla" stays short because what the counted meals used up is to buy (D16, D17):
 * with rules 10-11 of §4.8 to the letter it had about 28 items in such a week (FIX-17).
 * Data in `support/typical-week.ts` (October and November 2028).
 */
import type { APIRequestContext, APIResponse, Page } from '@playwright/test';

import { advanceDays, setToday } from './support/clock';
import { addDays } from './support/data-registry';
import { WEEK_APP_URL } from './support/env';
import { t } from './support/i18n';
import { openApp } from './support/navigation';
import { WEEK_TAP_BUDGET } from './support/tap-log';
import type { TapCounter } from './support/taps';
import { expect, test } from './support/test';
import { toast } from './support/toast';
import { COUNTED_WEEKS, WARM_UP_MONDAY, type CountedWeek } from './support/typical-week';

test.use({ baseURL: WEEK_APP_URL });

const SETTINGS = { household_size: 1, language: 'it', bring_list: null };
/** Taps of §5.3 besides "Controlla": Proponimi, 2 "cambia", Accetta tutto, 3 in the sheet. */
const FIXED_TAPS = 7;

interface ListItem {
  key: string;
}
interface ShoppingList {
  check: ListItem[];
  aisles: { items: ListItem[] }[];
}

async function ok<T>(response: Promise<APIResponse>, status = 200): Promise<T> {
  const answer = await response;
  expect(answer.status(), await answer.text()).toBe(status);
  return (await answer.json()) as T;
}

/**
 * The premise of §5.3 (not counted): the demo data on the warm-up Monday, Proponimi → Accetta
 * tutto for that week, then "Ho fatto la spesa" with everything (the items of "Controlla"
 * without an answer are bought, §4.7).
 */
async function warmUp(request: APIRequestContext): Promise<void> {
  await ok(request.patch('/api/settings', { data: SETTINGS }));
  const day = WARM_UP_MONDAY;
  await ok(request.post(`/api/demo?today=${day}`));
  await ok(request.post(`/api/plan/proposals?today=${day}&week=${day}`));
  await ok(request.post(`/api/plan/proposals/accept?today=${day}&week=${day}`));
  const list = await ok<ShoppingList>(request.get(`/api/shopping?today=${day}`));
  const items = [...list.check, ...list.aisles.flatMap((aisle) => aisle.items)].map(({ key }) => ({ key }));
  expect(items.length).toBeGreaterThan(10);
  await ok(request.post(`/api/shopping/bulk-purchase?today=${day}`, { data: { items } }), 201);
}

function navLink(page: Page, section: 'today' | 'plan' | 'shopping') {
  return page.getByRole('link', { name: t(`common:nav.${section}`), exact: true });
}

/** One week of §5.3 in the browser; returns how many items "Controlla" had. */
async function walkTheWeek(page: Page, taps: TapCounter, week: CountedWeek): Promise<number> {
  const { monday } = week;
  const sunday = addDays(monday, -1);

  // --- Sunday evening: plan the next week ---------------------------------------------
  await setToday(page, sunday, '18:00');
  await openApp(page, '/');
  taps.moment('Domenica, pianificazione');
  await taps.navigate(navLink(page, 'plan'), '/plan');
  await taps.navigate(page.getByRole('link', { name: t('plan:week.next') }), `/plan?week=${monday}`);
  await expect(page.locator('[data-slot]')).toHaveCount(14);
  await taps.tap(page.getByRole('button', { name: t('plan:proposals.propose') }), 'Proponimi');
  const drafts = page.locator('[data-draft="true"]');
  await expect(drafts).toHaveCount(14);
  for (const [day, meal] of [
    [addDays(monday, 1), 'dinner'],
    [addDays(monday, 3), 'lunch'],
  ] as const) {
    const slot = page.locator(`[data-slot="${day}:${meal}"]`);
    const before = await slot.textContent();
    await taps.tap(slot.getByRole('button', { name: new RegExp(`^${t('plan:proposals.change')}`) }), 'cambia');
    await expect(slot).not.toHaveText(before ?? '');
    await expect(slot).toHaveAttribute('data-draft', 'true');
  }
  await taps.tap(page.getByRole('button', { name: t('plan:proposals.acceptAll') }), 'Accetta tutto');
  await expect(drafts).toHaveCount(0);
  await expect(page.locator('[data-slot][data-kind="recipe"]')).toHaveCount(14);

  // --- Monday: "Controlla prima di uscire", every item answered, then the shop ------------
  await advanceDays(page, 1);
  taps.moment('Prima della spesa');
  await taps.navigate(navLink(page, 'shopping'), '/shopping');
  await expect(page.getByRole('button', { name: t('shopping:bulk.open') })).toBeVisible();
  const check = page.getByRole('list', { name: t('shopping:check.label') });
  const rows = check.locator('[data-item]');
  const checked = await rows.count();
  for (let n = checked; n > 0; n -= 1) {
    const row = rows.first();
    const key = await row.getAttribute('data-item');
    const have = (checked - n) % 2 === 0;
    const answer = have ? t('shopping:check.have') : t('shopping:check.toBuy');
    await taps.tap(row.getByRole('button', { name: answer }), `Controlla: ${key} → ${have ? 'have' : 'to_buy'}`);
    await expect(rows).toHaveCount(n - 1);
  }
  await expect(check).toHaveCount(0); // closes by itself when empty (§4.7)

  if (week.bring) {
    taps.moment('Al supermercato con Bring!');
    const sent = page.waitForResponse((response) => response.url().includes('/api/bring/send'));
    await taps.tap(page.getByRole('button', { name: t('bring:send.action') }), 'Invia a Bring!');
    expect((await sent).status()).toBe(200);
    await expect(toast(page, 'Casa')).toBeVisible();
    taps.moment('A casa, dopo la spesa');
  } else {
    taps.moment('Al supermercato');
  }
  await taps.tap(page.getByRole('button', { name: t('shopping:bulk.open') }), 'Ho fatto la spesa');
  const sheet = page.getByRole('dialog', { name: t('shopping:bulk.title') });
  const boxes = sheet.getByRole('checkbox');
  const count = await boxes.count();
  // What the warm-up week used up is to buy, not to check (D16, D17).
  expect(count).toBeGreaterThan(checked);
  const notFound = boxes.first();
  await taps.tap(notFound, 'togli una voce non trovata');
  await expect(notFound).toHaveAttribute('aria-checked', 'false');
  await taps.tap(sheet.getByRole('button', { name: t('shopping:bulk.confirm', { count: count - 1 }) }), 'Conferma');
  await expect(sheet).toBeHidden();
  await expect(toast(page, t('shopping:bulk.done_other', { count: count - 1 }))).toBeVisible();
  // Only the item not found is still to buy.
  await expect(page.getByRole('button', { name: t('shopping:bulk.open') })).toBeVisible();

  // --- During the week: meals counted in silence, cards and questions ignored ------------
  taps.moment('Durante la settimana');
  await advanceDays(page, 2); // Wednesday: Monday and Tuesday are done
  await taps.navigate(navLink(page, 'today'), '/');
  await expect(page.getByRole('region', { name: t('cards:section') })).toBeVisible();
  await advanceDays(page, 4); // Sunday: the cards of Tuesday expired without an answer
  await taps.navigate(navLink(page, 'plan'), '/plan');
  await taps.navigate(navLink(page, 'today'), '/');
  // Sunday's meals of the planned week, ready to cook: nothing asked first.
  await expect(page.getByRole('region', { name: t('today:meals.title') })).toBeVisible();
  return checked;
}

// The weeks follow each other: the second one shops with the pantry the first one left.
test.describe.serial('Settimana tipo (§5.3, passo 12)', () => {
  for (const [index, week] of COUNTED_WEEKS.entries()) {
    const extra = week.bring ? 1 : 0;
    test(`@flow settimana tipo ${week.name}: Controlla breve, entro ${WEEK_TAP_BUDGET} tocchi`, async ({
      page,
      request,
      taps,
      captureScreenshot,
    }) => {
      test.setTimeout(120_000);
      if (index === 0) await warmUp(request);
      if (week.bring) {
        // Chosen once in the settings menu, not part of a week.
        await ok(request.patch('/api/settings', { data: { bring_list: 'fake-home' } }));
      }

      const checked = await walkTheWeek(page, taps, week);
      await captureScreenshot(week.bring ? 'typical-week-bring-sunday' : 'typical-week-sunday');
      test.info().annotations.push({ type: 'Controlla prima di uscire', description: `${checked} voci` });

      expect(taps.total).toBe(FIXED_TAPS + extra + checked);
      await taps.expectWithinBudget();
    });
  }
});
