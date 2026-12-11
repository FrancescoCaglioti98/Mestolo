import { useEffect } from 'react';

import { applyLanguage } from '../../lib/i18n';
import { useSettings } from './api';

/**
 * Applies the saved language (`language` setting) as soon as the settings are read,
 * and again whenever it changes (also optimistically, from the settings menu). The
 * copy in `localStorage` (`src/lib/i18n.ts`) only makes the first paint right.
 * Mounted once in `App.tsx`; renders nothing.
 */
export function SavedLanguage() {
  const language = useSettings().data?.language;
  useEffect(() => {
    if (language) void applyLanguage(language);
  }, [language]);
  return null;
}
