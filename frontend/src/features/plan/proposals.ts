/**
 * Texts of the Proponimi drafts (namespace `plan`): the "perché" chips are written here
 * from the codes and parameters of the server (docs/API.md, "Proponimi (T25)").
 */
import type { TFunction } from 'i18next';

import type { DraftReason, Slot } from './types';

const KNOWN_REASONS = new Set(['to_try', 'wish', 'uses_ingredient', 'favorite', 'liked', 'not_cooked_lately', 'never_cooked']);

/** The name of an ingredient to use: the catalog name in the UI language, or the text. */
function ingredientName(reason: DraftReason, language: string): string {
  const { name_it: it, name_en: en, text, ingredient_id: id } = reason.params;
  const name = (language.startsWith('en') ? en : it) ?? it ?? text ?? id ?? '';
  return name;
}

/** "Da provare", "Voglia: pesce", "Da usare: zucchina", …; `null` for an unknown code. */
export function draftReasonText(t: TFunction, language: string, reason: DraftReason): string | null {
  if (!KNOWN_REASONS.has(reason.code)) return null;
  return t(`plan:proposals.reason.${reason.code}`, {
    wish: reason.params.wish ?? '',
    name: ingredientName(reason, language),
    count: reason.params.days ?? 0,
  });
}

/** Whether the week shows at least one draft ("Accetta tutto" and "Scarta" appear). */
export function hasDrafts(slots: readonly Slot[]): boolean {
  return slots.some((slot) => Boolean(slot.draft));
}
