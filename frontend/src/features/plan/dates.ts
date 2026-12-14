/**
 * Calendar helpers of the plan. Days are `YYYY-MM-DD` strings in the client's local
 * calendar ("today" is decided by the client, CLAUDE.md "Date"); a week starts on
 * Monday (PIANO.md §2).
 */
import { parseDay } from '../../lib/today';
import type { Meal } from './types';

function pad(value: number): string {
  return String(value).padStart(2, '0');
}

function toDay(date: Date): string {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

/** `day` moved by `days` calendar days (DST-safe: local noon arithmetic). */
export function addDays(day: string, days: number): string {
  const date = parseDay(day);
  date.setHours(12);
  date.setDate(date.getDate() + days);
  return toDay(date);
}

/** The Monday of the week of `day`. */
export function mondayOf(day: string): string {
  const weekday = parseDay(day).getDay(); // 0 = Sunday
  return addDays(day, -((weekday + 6) % 7));
}

/** True if `day` is a real `YYYY-MM-DD` Monday. */
export function isMondayDay(day: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return false;
  const date = parseDay(day);
  return toDay(date) === day && date.getDay() === 1;
}

/** The 7 days of the week starting on `monday`. */
export function weekDays(monday: string): string[] {
  return Array.from({ length: 7 }, (_, index) => addDays(monday, index));
}

/** Order of a meal in the day (lunch before dinner). */
export function mealOrder(day: string, meal: Meal): string {
  return `${day}:${meal === 'lunch' ? 0 : 1}`;
}

/** "lunedì 14 dicembre" (long) in `language`. */
export function formatLongDay(day: string, language: string): string {
  return new Intl.DateTimeFormat(language, { weekday: 'long', day: 'numeric', month: 'long' }).format(
    parseDay(day),
  );
}

/** "lun 14" (short) in `language`. */
export function formatShortDay(day: string, language: string): string {
  return new Intl.DateTimeFormat(language, { weekday: 'short', day: 'numeric' }).format(parseDay(day));
}

/** "14–20 dicembre" (or "28 dicembre – 3 gennaio") for the week starting on `monday`. */
export function formatWeek(monday: string, language: string): string {
  const start = parseDay(monday);
  const end = parseDay(addDays(monday, 6));
  const dayMonth = new Intl.DateTimeFormat(language, { day: 'numeric', month: 'long' });
  // Not `formatRange`: its output differs between ICU versions ("01–07 marzo", years
  // repeated across New Year).
  if (start.getMonth() === end.getMonth()) {
    // The day of the end date becomes "14–20" wherever the language puts it:
    // "14–20 dicembre", "December 14–20".
    const day = new Intl.NumberFormat(language).format(start.getDate());
    return dayMonth
      .formatToParts(end)
      .map((part) => (part.type === 'day' ? `${day}–${part.value}` : part.value))
      .join('');
  }
  return `${dayMonth.format(start)} – ${dayMonth.format(end)}`;
}
