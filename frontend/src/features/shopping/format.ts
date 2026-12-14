/**
 * Texts of the shopping list built from translations (namespace `shopping`): names of the
 * items, quantities, "a cosa serve", error messages from the API codes. The server
 * computes everything (CLAUDE.md: codes and numbers, never sentences).
 */
import type { TFunction } from 'i18next';

import { formatIndicative, formatQuantity, type IndicativeQuantity } from '../../lib/quantity';
import { parseDay } from '../../lib/today';
import { apiErrorDetail } from '../plan/format';
import type { ItemUse, ShoppingItem, ShoppingList } from './types';

/** The name of an item in the UI language, with a capital letter. */
export function itemName(item: Pick<ShoppingItem, 'label' | 'name_en'>, language: string): string {
  const name = language.startsWith('en') && item.name_en ? item.name_en : item.label;
  return name.charAt(0).toLocaleUpperCase(language) + name.slice(1);
}

/** Several indicative quantities in one text ("4 · circa 2 cucchiai"); empty if none. */
export function quantitiesText(t: TFunction, quantities: IndicativeQuantity[], language: string): string {
  return quantities.map((q) => formatIndicative(t, q, language)).join(' + ');
}

/** "a cosa serve" of one meal: "Risotto (mar 5 · cena) 400 g", "… q.b.". */
export function mealUseText(t: TFunction, use: ItemUse, language: string): string {
  const day = new Intl.DateTimeFormat(language, { weekday: 'short', day: 'numeric' }).format(parseDay(use.date));
  const amounts = use.amounts.map((a) => formatQuantity(t, a, language)).join(' + ');
  const quantity = amounts || (use.to_taste ? t('shopping:uses.toTaste') : '');
  return t('shopping:uses.meal', {
    recipe: use.recipe_title,
    day,
    meal: t(`shopping:meals.${use.meal}`),
    quantity,
  }).trim();
}

/** The items "Ho fatto la spesa" proposes: "Controlla" without an answer, then to buy (§4.7). */
export function itemsToBuy(list: ShoppingList): ShoppingItem[] {
  return [...list.check, ...list.aisles.flatMap((group) => group.items)];
}

/** The translated message of a failed action (a generic one for unknown errors). */
export function shoppingErrorText(t: TFunction, error: unknown): string {
  const detail = apiErrorDetail(error);
  if (detail === null) return t('shopping:saveError');
  return t(`shopping:errors.${detail.code}`, { defaultValue: t('shopping:saveError') });
}
