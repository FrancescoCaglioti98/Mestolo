import { useCallback, useEffect, useState } from 'react';

import { ringAlarm, unlockAlarm } from './alarm';
import {
  dueTimers,
  loadTimers,
  markAlerted,
  removeTimer,
  saveTimers,
  startTimer,
  timersOf,
  type CookingTimer,
} from './timers';

const TICK_MS = 1000;

function storage(): Storage | undefined {
  try {
    return globalThis.localStorage;
  } catch {
    return undefined;
  }
}

/**
 * The timers of one recipe in the cooking mode: started from a step, counting down every
 * second, saved in `localStorage` at every change (they survive a reload), ringing once
 * when due (also when the page comes back after the end).
 */
export function useCookingTimers(recipeId: number) {
  const [all, setAll] = useState<CookingTimer[]>(() => loadTimers(storage()));
  const [now, setNow] = useState(() => Date.now());

  // Every change starts from the saved timers (another tab may have changed them).
  const update = useCallback((change: (timers: CookingTimer[]) => CookingTimer[]) => {
    const next = change(loadTimers(storage()));
    saveTimers(storage(), next);
    setAll(next);
  }, []);

  // Every second: the clock moves on and the timers that reached their end ring once
  // (also the first second after a reload, when a timer ended while the page was gone).
  useEffect(() => {
    const tick = () => {
      const at = Date.now();
      setNow(at);
      const due = dueTimers(timersOf(loadTimers(storage()), recipeId), at);
      if (due.length === 0) return;
      ringAlarm();
      update((timers) => markAlerted(timers, due.map((timer) => timer.id)));
    };
    const id = window.setInterval(tick, TICK_MS);
    return () => window.clearInterval(id);
  }, [recipeId, update]);

  const start = useCallback(
    (timer: Pick<CookingTimer, 'step' | 'text' | 'seconds'>) => {
      unlockAlarm();
      const at = Date.now();
      setNow(at);
      update((timers) => startTimer(timers, { ...timer, recipeId }, at));
    },
    [recipeId, update],
  );

  const remove = useCallback((id: string) => update((timers) => removeTimer(timers, id)), [update]);

  /** At the end of the cooking its timers are gone. */
  const clear = useCallback(
    () => update((timers) => timers.filter((timer) => timer.recipeId !== recipeId)),
    [recipeId, update],
  );

  return { timers: timersOf(all, recipeId), now, start, remove, clear };
}
