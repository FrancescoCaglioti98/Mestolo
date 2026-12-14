/**
 * Texts of Bring! (namespace `bring`): what is sent and the messages of the API codes.
 */
import type { TFunction } from 'i18next';

import { apiErrorDetail } from '../plan/format';
import { itemName, quantitiesText } from '../shopping/format';
import type { ShoppingItem } from '../shopping/types';
import type { BringItem, BringList } from './api';

/** The items to send, with the name and the quantity as the page shows them ("circa 600 g"). */
export function bringItems(t: TFunction, items: ShoppingItem[], language: string): BringItem[] {
  return items.map((item) => ({
    key: item.key,
    name: itemName(item, language),
    spec: quantitiesText(t, item.quantity, language),
  }));
}

/** The translated message of a failed call to Bring! (a generic one for unknown errors). */
export function bringErrorText(t: TFunction, error: unknown): string {
  const detail = apiErrorDetail(error);
  const fallback = t('bring:errors.generic');
  if (detail === null) return fallback;
  if (detail.code === 'bring_failed') {
    const reason = String(detail.params.reason ?? '');
    return t(`bring:errors.bring_failed.${reason}`, { defaultValue: t('bring:errors.bring_failed.response') });
  }
  return t(`bring:errors.${detail.code}`, { defaultValue: fallback });
}

/** The list of `lists` that the setting `saved` names: by id, or by a name typed before T43. */
export function chosenList(lists: BringList[], saved: string | null): BringList | undefined {
  if (saved === null || saved.trim() === '') return lists.length === 1 ? lists[0] : undefined;
  const key = (name: string) => name.toLocaleLowerCase().split(/\s+/).filter(Boolean).join(' ');
  return lists.find((list) => list.id === saved) ?? lists.find((list) => key(list.name) === key(saved));
}
