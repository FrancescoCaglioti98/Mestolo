/** Display helpers of the home (pure, no React). */
import { parseDay } from '../../lib/today';
import { mondayOf } from '../plan/dates';
import type { ProductNames } from './types';

/** The product name in the UI language, with a capital letter. */
export function productName(item: Pick<ProductNames, 'name_it' | 'name_en'>, language: string): string {
  const name = language.startsWith('en') ? item.name_en : item.name_it;
  return name.charAt(0).toLocaleUpperCase(language) + name.slice(1);
}

/** Days from `today` to `day` (both `YYYY-MM-DD`). */
export function daysBetween(today: string, day: string): number {
  return Math.round((parseDay(day).getTime() - parseDay(today).getTime()) / 86_400_000);
}

/** Key of `today:expiring.when_*`: today, tomorrow or a weekday (within 5 days). */
export function expiryKey(today: string, expiresOn: string): string {
  const days = daysBetween(today, expiresOn);
  return days <= 0 ? 'expiring.when_today' : days === 1 ? 'expiring.when_tomorrow' : 'expiring.when_other';
}

/** The weekday of `day` in `language` ("venerdì"). */
export function weekday(day: string, language: string): string {
  return new Intl.DateTimeFormat(language, { weekday: 'long' }).format(parseDay(day));
}

/** "3 giu" in `language`. */
export function shortDay(day: string, language: string): string {
  return new Intl.DateTimeFormat(language, { day: 'numeric', month: 'short' }).format(parseDay(day));
}

/** The plan URL of the week `monday` (`/plan` for the week of `today`). */
export function planWeekPath(monday: string, today: string): string {
  return monday === mondayOf(today) ? '/plan' : `/plan?week=${monday}`;
}
