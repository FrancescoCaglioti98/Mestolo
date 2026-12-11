/**
 * Texts of the plan built from translations (namespace `plan`): meal names, error
 * messages from the API codes (CLAUDE.md: the server sends codes + parameters).
 */
import type { TFunction } from 'i18next';

import { ApiError } from '../../lib/api';
import { formatLongDay, formatShortDay } from './dates';
import type { MealRef } from './types';

/** Parameters of an API error that are days (`YYYY-MM-DD`): shown as "lunedì 14 dicembre". */
const DAY_PARAMS = new Set(['until', 'date', 'from', 'to', 'week']);

/** The `{code, params}` of an application error of the API, or `null`. */
export function apiErrorDetail(error: unknown): { code: string; params: Record<string, unknown> } | null {
  if (!(error instanceof ApiError)) return null;
  const detail = (error.body as { detail?: unknown } | null)?.detail;
  if (detail && typeof detail === 'object' && 'code' in detail && typeof detail.code === 'string') {
    const params = 'params' in detail && detail.params && typeof detail.params === 'object' ? detail.params : {};
    return { code: detail.code, params: params as Record<string, unknown> };
  }
  return null;
}

/** The translated message of a failed plan action (a generic one for unknown errors). */
export function planErrorText(t: TFunction, language: string, error: unknown): string {
  const detail = apiErrorDetail(error);
  if (detail === null) return t('plan:errors.generic');
  const key = `plan:errors.${detail.code}`;
  const params = Object.fromEntries(
    Object.entries(detail.params).map(([name, value]) => [
      name,
      DAY_PARAMS.has(name) && typeof value === 'string' ? formatLongDay(value, language) : value,
    ]),
  );
  return t(key, { ...params, defaultValue: t('plan:errors.generic') });
}

/** "mar 15 · cena": a short reference to a meal (lists, toasts). */
export function shortMealRef(t: TFunction, language: string, ref: MealRef): string {
  return t('plan:mealRef', { day: formatShortDay(ref.date, language), meal: t(`plan:meal.${ref.meal}`) });
}

/** "martedì 15 dicembre · cena": a long reference (sheet titles, accessible names). */
export function longMealRef(t: TFunction, language: string, ref: MealRef): string {
  return t('plan:mealRef', { day: formatLongDay(ref.date, language), meal: t(`plan:meal.${ref.meal}`) });
}
