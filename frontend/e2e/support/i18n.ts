/**
 * Read UI texts from the translation files, so specs never hardcode them
 * (`src/locales/<lang>/<namespace>.json`, the same files the app loads).
 *
 *   t('common:notFound.title')            // "Pagina non trovata"
 *   t('common:start.backend.ok', {}, 'en') // English
 */
import fs from 'node:fs';
import path from 'node:path';

import { FRONTEND_DIR } from './env';

export type Language = 'it' | 'en';

const cache = new Map<string, unknown>();

function load(lang: Language, namespace: string): unknown {
  const file = path.join(FRONTEND_DIR, 'src', 'locales', lang, `${namespace}.json`);
  if (!cache.has(file)) cache.set(file, JSON.parse(fs.readFileSync(file, 'utf8')));
  return cache.get(file);
}

export function t(
  key: string,
  params: Record<string, string | number> = {},
  lang: Language = 'it',
): string {
  const [namespace, dotted] = key.includes(':') ? key.split(':', 2) : ['common', key];
  let value: unknown = load(lang, namespace as string);
  for (const part of (dotted as string).split('.')) {
    value = (value as Record<string, unknown> | undefined)?.[part];
  }
  if (typeof value !== 'string') throw new Error(`missing translation "${key}" (${lang})`);
  return value.replace(/\{\{\s*(\w+)\s*\}\}/g, (_, name: string) => {
    if (!(name in params)) throw new Error(`missing parameter "${name}" for "${key}"`);
    return String(params[name]);
  });
}
