/** Display helpers of the meal cards (pure, no React). */
import { ApiError } from '../../lib/api';
import { parseDay } from '../../lib/today';
import type { FreshChip, MealCard } from './types';

/** The name of a fresh product in the UI language, with a capital letter. */
export function chipName(chip: Pick<FreshChip, 'name_it' | 'name_en'>, language: string): string {
  const name = language.startsWith('en') ? chip.name_en : chip.name_it;
  return name.charAt(0).toLocaleUpperCase(language) + name.slice(1);
}

/** Key of `cards:when.*` for the day of the meal: today, yesterday or another day. */
export function whenKey(card: Pick<MealCard, 'date' | 'meal'>, today: string): string {
  const days = Math.round((parseDay(today).getTime() - parseDay(card.date).getTime()) / 86_400_000);
  const day = days === 0 ? 'today' : days === 1 ? 'yesterday' : 'other';
  // A cooking outside the plan (T52) is neither lunch nor dinner.
  return `when.${card.meal ?? 'cooked'}_${day}`;
}

/** The weekday of the meal (for `when.*_other`). */
export function weekday(day: string, language: string): string {
  return new Intl.DateTimeFormat(language, { weekday: 'long' }).format(parseDay(day));
}

/** Key of `cards:errors.*` for a failed mutation. */
export function errorKey(error: unknown): string {
  if (error instanceof ApiError && typeof error.body === 'object' && error.body !== null) {
    const detail = (error.body as { detail?: { code?: unknown } }).detail;
    if (detail?.code === 'card_closed' || detail?.code === 'card_not_found') return 'errors.closed';
  }
  return 'errors.save';
}
