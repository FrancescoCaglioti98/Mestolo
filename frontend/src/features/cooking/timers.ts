/**
 * Timers of the cooking mode (PIANO.md §4.10): several at once, and they **survive a
 * reload** of the page. Each timer keeps the instant it ends (`endsAt`, epoch ms), so
 * the remaining time is always `endsAt - now`, whatever happened to the page meanwhile.
 * They live in the browser (`localStorage`): nothing to save on the server.
 *
 * Pure functions (the storage is an argument); the React side is `useCookingTimers`.
 */

export const TIMERS_STORAGE_KEY = 'mestolo.cooking.timers';

export interface CookingTimer {
  id: string;
  recipeId: number;
  /** Number of the step (1-based, in the whole recipe) the timer comes from. */
  step: number;
  /** The duration as written in the step ("10 minuti"). */
  text: string;
  seconds: number;
  /** Epoch ms when it rings. */
  endsAt: number;
  /** The alarm already rang (it does not ring again after a reload). */
  alerted: boolean;
}

export interface TimerStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

function isTimer(value: unknown): value is CookingTimer {
  if (typeof value !== 'object' || value === null) return false;
  const timer = value as Record<string, unknown>;
  return (
    typeof timer.id === 'string' &&
    typeof timer.recipeId === 'number' &&
    typeof timer.step === 'number' &&
    typeof timer.text === 'string' &&
    typeof timer.seconds === 'number' &&
    typeof timer.endsAt === 'number' &&
    typeof timer.alerted === 'boolean'
  );
}

/** The saved timers (an unreadable or broken value counts as none). */
export function loadTimers(storage: TimerStorage | undefined): CookingTimer[] {
  try {
    const raw = storage?.getItem(TIMERS_STORAGE_KEY);
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(parsed) ? parsed.filter(isTimer) : [];
  } catch {
    return [];
  }
}

export function saveTimers(storage: TimerStorage | undefined, timers: readonly CookingTimer[]): void {
  try {
    storage?.setItem(TIMERS_STORAGE_KEY, JSON.stringify(timers));
  } catch {
    // storage disabled (private mode): the timers still run on this page
  }
}

let counter = 0;

/** A new timer of `seconds` from `now`, added to `timers`. */
export function startTimer(
  timers: readonly CookingTimer[],
  start: Pick<CookingTimer, 'recipeId' | 'step' | 'text' | 'seconds'>,
  now: number,
): CookingTimer[] {
  counter += 1;
  const id = `${now.toString(36)}-${counter}`;
  return [...timers, { ...start, id, endsAt: now + start.seconds * 1000, alerted: false }];
}

export function removeTimer(timers: readonly CookingTimer[], id: string): CookingTimer[] {
  return timers.filter((timer) => timer.id !== id);
}

/** The timers of one recipe, the first to ring first. */
export function timersOf(timers: readonly CookingTimer[], recipeId: number): CookingTimer[] {
  return timers.filter((timer) => timer.recipeId === recipeId).sort((a, b) => a.endsAt - b.endsAt);
}

/** Whole seconds left (rounded up, never below 0). */
export function remainingSeconds(timer: CookingTimer, now: number): number {
  return Math.max(0, Math.ceil((timer.endsAt - now) / 1000));
}

/** The timers that have reached their end and did not ring yet. */
export function dueTimers(timers: readonly CookingTimer[], now: number): CookingTimer[] {
  return timers.filter((timer) => !timer.alerted && timer.endsAt <= now);
}

/** `timers` with `ids` marked as rung. */
export function markAlerted(timers: readonly CookingTimer[], ids: readonly string[]): CookingTimer[] {
  return timers.map((timer) => (ids.includes(timer.id) ? { ...timer, alerted: true } : timer));
}

/** "9:05", "59:59", "1:02:03". */
export function formatClock(seconds: number): string {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const secs = seconds % 60;
  const pad = (n: number) => String(n).padStart(2, '0');
  return hours > 0 ? `${hours}:${pad(minutes)}:${pad(secs)}` : `${minutes}:${pad(secs)}`;
}
