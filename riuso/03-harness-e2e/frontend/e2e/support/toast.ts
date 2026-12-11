/**
 * The visible toast with a given message (`src/components/ui/Toast.tsx`).
 *
 * Do not look for a toast with `page.getByText(message)`: for about one second after
 * a toast opens, Radix Toast also copies its text into a visually hidden
 * `role="status"` live region (the screen-reader announcement, "Notifica
 * Impostazione salvata"), so the plain text matches two elements and Playwright fails
 * for strict mode, depending on timing. This locator looks only at the toasts
 * listed in the notifications region and stays strict: two visible toasts with the
 * same message still fail the test.
 */
import type { Locator, Page } from '@playwright/test';

import { t, type Language } from './i18n';

/** Radix replaces `{hotkey}` in the viewport label with the default hotkey (F8). */
const VIEWPORT_HOTKEY = 'F8';

export function toast(page: Page, message: string, lang: Language = 'it'): Locator {
  const viewport = page.getByRole('region', {
    name: t('common:toast.viewport', {}, lang).replace('{hotkey}', VIEWPORT_HOTKEY),
  });
  return viewport.getByRole('listitem').filter({ hasText: message });
}
