import { describe, expect, it } from 'vitest';

import i18n, { buildResources, namespaces, resources, SUPPORTED_LANGUAGES } from './i18n';

type Tree = { [key: string]: string | Tree };

function flattenKeys(tree: Tree, prefix = ''): string[] {
  return Object.entries(tree).flatMap(([key, value]) =>
    typeof value === 'string' ? [`${prefix}${key}`] : flattenKeys(value, `${prefix}${key}.`),
  );
}

describe('buildResources', () => {
  it('maps locales/<lang>/<namespace>.json to resources[lang][namespace]', () => {
    const built = buildResources({
      '../locales/it/recipes.json': { default: { title: 'Ricette' } },
      '../locales/en/recipes.json': { default: { title: 'Recipes' } },
      '../locales/it/common.json': { appName: 'Mestolo' },
      '../somewhere/else.json': { default: { ignored: true } },
    });
    expect(built).toEqual({
      it: { recipes: { title: 'Ricette' }, common: { appName: 'Mestolo' } },
      en: { recipes: { title: 'Recipes' } },
    });
  });
});

describe('locale files', () => {
  it('are loaded automatically, including common', () => {
    expect(namespaces).toContain('common');
    expect(namespaces).toContain('status');
    expect(i18n.t('common:appName')).toBe('Mestolo');
  });

  it('exist for every supported language with the same namespaces and keys', () => {
    const [reference, ...others] = SUPPORTED_LANGUAGES;
    const refLang = resources[reference];
    expect(refLang).toBeDefined();
    for (const lang of others) {
      const other = resources[lang];
      expect(other, `missing language ${lang}`).toBeDefined();
      expect(Object.keys(other ?? {}).sort()).toEqual(Object.keys(refLang ?? {}).sort());
      for (const ns of Object.keys(refLang ?? {})) {
        expect(flattenKeys((other?.[ns] ?? {}) as Tree).sort(), `${lang}/${ns}.json`).toEqual(
          flattenKeys(refLang?.[ns] as Tree).sort(),
        );
      }
    }
  });

  it('contain no empty strings', () => {
    for (const [lang, language] of Object.entries(resources)) {
      for (const [ns, tree] of Object.entries(language)) {
        const values = JSON.stringify(tree);
        expect(values.includes('""'), `${lang}/${ns}.json has an empty value`).toBe(false);
      }
    }
  });
});
