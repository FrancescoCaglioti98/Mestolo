import { describe, expect, it } from 'vitest';

import {
  dueTimers,
  formatClock,
  loadTimers,
  markAlerted,
  remainingSeconds,
  removeTimer,
  saveTimers,
  startTimer,
  timersOf,
  TIMERS_STORAGE_KEY,
  type TimerStorage,
} from './timers';

function memory(): TimerStorage & { data: Map<string, string> } {
  const data = new Map<string, string>();
  return { data, getItem: (key) => data.get(key) ?? null, setItem: (key, value) => void data.set(key, value) };
}

const NOW = Date.UTC(2028, 3, 17, 18);
const TEN = { recipeId: 7, step: 2, text: '10 minuti', seconds: 600 };

describe('cooking timers', () => {
  it('count down from the instant they end', () => {
    const [timer] = startTimer([], TEN, NOW);
    expect(remainingSeconds(timer!, NOW)).toBe(600);
    expect(remainingSeconds(timer!, NOW + 61_500)).toBe(539);
    expect(remainingSeconds(timer!, NOW + 700_000)).toBe(0);
  });

  it('survive a reload: saved and read back with the same end', () => {
    const storage = memory();
    const timers = startTimer(startTimer([], TEN, NOW), { ...TEN, step: 3, text: '2 ore', seconds: 7200 }, NOW);
    saveTimers(storage, timers);

    const reloaded = loadTimers(storage);
    expect(reloaded).toEqual(timers);
    // After a reload 2 minutes later the countdown goes on where it was.
    expect(reloaded.map((t) => remainingSeconds(t, NOW + 120_000))).toEqual([480, 7080]);
  });

  it('ignore a broken saved value', () => {
    const storage = memory();
    storage.data.set(TIMERS_STORAGE_KEY, '{not json');
    expect(loadTimers(storage)).toEqual([]);
    storage.data.set(TIMERS_STORAGE_KEY, JSON.stringify([{ id: 1 }, 'x']));
    expect(loadTimers(storage)).toEqual([]);
    expect(loadTimers(undefined)).toEqual([]);
  });

  it('ring once when due, several at once', () => {
    let timers = startTimer(startTimer([], TEN, NOW), { ...TEN, seconds: 60 }, NOW);
    expect(dueTimers(timers, NOW + 59_000)).toEqual([]);
    const due = dueTimers(timers, NOW + 60_000);
    expect(due.map((t) => t.seconds)).toEqual([60]);
    timers = markAlerted(timers, due.map((t) => t.id));
    expect(dueTimers(timers, NOW + 60_000)).toEqual([]);
    expect(dueTimers(timers, NOW + 600_000).map((t) => t.seconds)).toEqual([600]);
  });

  it('belong to their recipe, the first to ring first, and can be removed', () => {
    const timers = startTimer(
      startTimer(startTimer([], TEN, NOW), { ...TEN, seconds: 60 }, NOW),
      { ...TEN, recipeId: 8 },
      NOW,
    );
    const mine = timersOf(timers, 7);
    expect(mine.map((t) => t.seconds)).toEqual([60, 600]);
    expect(timersOf(removeTimer(timers, mine[0]!.id), 7).map((t) => t.seconds)).toEqual([600]);
  });

  it('show minutes and seconds (hours when needed)', () => {
    expect(formatClock(600)).toBe('10:00');
    expect(formatClock(545)).toBe('9:05');
    expect(formatClock(3723)).toBe('1:02:03');
    expect(formatClock(0)).toBe('0:00');
  });
});
