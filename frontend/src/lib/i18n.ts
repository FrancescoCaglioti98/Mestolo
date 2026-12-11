import i18n, { type Resource, type ResourceLanguage } from 'i18next';
import { initReactI18next } from 'react-i18next';

/**
 * Translations are loaded automatically from `src/locales/<lang>/<namespace>.json`:
 * one namespace per feature (e.g. `locales/it/recipes.json` → namespace `recipes`)
 * plus `common`. Adding a file is enough, nothing to register.
 */
export const SUPPORTED_LANGUAGES = ['it', 'en'] as const;
export type Language = (typeof SUPPORTED_LANGUAGES)[number];
export const DEFAULT_LANGUAGE: Language = 'it';
export const DEFAULT_NAMESPACE = 'common';

const LOCALE_PATH = /\/locales\/([^/]+)\/([^/]+)\.json$/;

/** Build i18next resources from `import.meta.glob` results keyed by file path. */
export function buildResources(modules: Record<string, unknown>): Resource {
  const resources: Resource = {};
  for (const [path, mod] of Object.entries(modules)) {
    const match = LOCALE_PATH.exec(path);
    if (!match) continue;
    const [, lang, namespace] = match as unknown as [string, string, string];
    const content = (mod as { default?: unknown }).default ?? mod;
    const language: ResourceLanguage = (resources[lang] ??= {});
    language[namespace] = content as ResourceLanguage[string];
  }
  return resources;
}

const localeModules = import.meta.glob('../locales/*/*.json', { eager: true });
export const resources = buildResources(localeModules);
export const namespaces = Array.from(
  new Set(Object.values(resources).flatMap((language) => Object.keys(language))),
).sort();

export function isLanguage(value: unknown): value is Language {
  return typeof value === 'string' && (SUPPORTED_LANGUAGES as readonly string[]).includes(value);
}

/**
 * Local copy of the UI language, read at startup so the first paint is already in
 * the right language. When the `language` setting exists (PIANO.md §3), the server
 * is the source of truth and the settings feature applies its value with
 * `applyLanguage` once loaded.
 */
export const LANGUAGE_STORAGE_KEY = 'mestolo.language';

function rememberedLanguage(): Language | undefined {
  try {
    const value = globalThis.localStorage?.getItem(LANGUAGE_STORAGE_KEY);
    return isLanguage(value) ? value : undefined;
  } catch {
    return undefined; // storage disabled (private mode): start in the default language
  }
}

/** The language the app starts with: the remembered one, or the default. */
export function startupLanguage(): Language {
  return rememberedLanguage() ?? DEFAULT_LANGUAGE;
}

/** The current UI language (the default one if i18next reports something else). */
export function currentLanguage(): Language {
  return isLanguage(i18n.language) ? i18n.language : DEFAULT_LANGUAGE;
}

/** Switch the UI to `language` and remember it for the next start. */
export async function applyLanguage(language: Language): Promise<void> {
  try {
    globalThis.localStorage?.setItem(LANGUAGE_STORAGE_KEY, language);
  } catch {
    // storage disabled: the language still applies to this page
  }
  if (i18n.language !== language) await i18n.changeLanguage(language);
}

// Keep <html lang> in sync with the UI language (screen readers, hyphenation).
i18n.on('languageChanged', (language) => {
  if (typeof document !== 'undefined') document.documentElement.lang = language;
});

void i18n.use(initReactI18next).init({
  resources,
  lng: rememberedLanguage() ?? DEFAULT_LANGUAGE,
  fallbackLng: DEFAULT_LANGUAGE,
  supportedLngs: [...SUPPORTED_LANGUAGES],
  ns: namespaces,
  defaultNS: DEFAULT_NAMESPACE,
  interpolation: { escapeValue: false },
  returnNull: false,
});

export default i18n;
