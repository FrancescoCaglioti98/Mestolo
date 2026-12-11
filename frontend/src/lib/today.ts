/**
 * "Today" is decided by the client (CLAUDE.md, "Date"; PIANO.md §2): every API call
 * whose answer depends on the day sends `?today=YYYY-MM-DD`, the **local** date of the
 * browser (never UTC, never the server's date).
 */

function pad(value: number): string {
  return String(value).padStart(2, '0');
}

/** The local date of `now` as `YYYY-MM-DD` (default: the browser clock). */
export function localToday(now: Date = new Date()): string {
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

/** A `YYYY-MM-DD` day as a local `Date` at midnight (for formatting; no time zone shift). */
export function parseDay(day: string): Date {
  const [year, month, date] = day.split('-').map(Number) as [number, number, number];
  return new Date(year, month - 1, date);
}
