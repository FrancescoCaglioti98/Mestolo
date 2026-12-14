import { useSyncExternalStore } from 'react';

/**
 * Whether the browser says it is online (`navigator.onLine`, updated by the `online` and
 * `offline` events). There is no offline mode (PIANO.md §4.13, D6): pages only use it to
 * show that changes are not available.
 */
export function useOnline(): boolean {
  return useSyncExternalStore(subscribe, () => navigator.onLine, () => true);
}

function subscribe(onChange: () => void): () => void {
  window.addEventListener('online', onChange);
  window.addEventListener('offline', onChange);
  return () => {
    window.removeEventListener('online', onChange);
    window.removeEventListener('offline', onChange);
  };
}
