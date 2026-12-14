import { useEffect } from 'react';

/**
 * Keep the screen on while the cooking mode is open (Screen Wake Lock API, PIANO.md
 * §4.10), if the browser allows it; otherwise nothing happens and nothing is asked.
 * The lock is released by the browser when the page is hidden: it is taken again when
 * the page comes back.
 */
export function useWakeLock(): void {
  useEffect(() => {
    const wakeLock = (navigator as Navigator & { wakeLock?: { request(type: 'screen'): Promise<WakeLockSentinel> } })
      .wakeLock;
    if (!wakeLock) return undefined;
    let sentinel: WakeLockSentinel | null = null;
    let active = true;
    const request = () => {
      if (document.visibilityState !== 'visible') return;
      wakeLock
        .request('screen')
        .then((lock) => {
          if (active) sentinel = lock;
          else void lock.release();
        })
        .catch(() => undefined);
    };
    request();
    document.addEventListener('visibilitychange', request);
    return () => {
      active = false;
      document.removeEventListener('visibilitychange', request);
      void sentinel?.release().catch(() => undefined);
    };
  }, []);
}
