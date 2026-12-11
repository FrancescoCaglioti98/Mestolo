import { useEffect, useState } from 'react';

/**
 * `value`, updated only after it stopped changing for `delayMs` (search fields, live
 * previews): one request when the user pauses, never a continuous polling.
 */
export function useDebouncedValue<T>(value: T, delayMs: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(timer);
  }, [value, delayMs]);
  return debounced;
}
