// @vitest-environment node
import { RuleTester } from 'eslint';
import tseslint from 'typescript-eslint';
import { describe, it } from 'vitest';

import rule from './no-literal-ui-text.js';

RuleTester.describe = describe;
RuleTester.it = it;
RuleTester.itOnly = it.only;

const tester = new RuleTester({
  languageOptions: {
    parser: tseslint.parser,
    parserOptions: { ecmaFeatures: { jsx: true } },
  },
});

const error = [{ messageId: 'text' }];

tester.run('no-literal-ui-text', rule, {
  valid: [
    "const a = <p>{t('recipes:title')}</p>;",
    "const a = <Button aria-label={t('common:actions.close')} />;",
    'const a = <span>{count} · {total}</span>;',
    'const a = <span> — 42 × 3 </span>;',
    'const a = <div className="flex gap-2" data-testid="backend-status" />;',
    'const a = <input type="number" id="servings" />;',
    'const a = <code>{name}</code>;',
    "const label = 'internal id'; const a = <p>{label}</p>;",
  ],
  invalid: [
    { code: 'const a = <p>Ciao</p>;', errors: error },
    { code: 'const a = <p>Pagina non trovata</p>;', errors: error },
    { code: "const a = <p>{'Ricette'}</p>;", errors: error },
    { code: 'const a = <p>{`Piano ${n}`}</p>;', errors: error },
    { code: 'const a = <>Spesa</>;', errors: error },
    { code: 'const a = <button aria-label="Chiudi" />;', errors: error },
    { code: "const a = <Input label={'Nome'} />;", errors: error },
    { code: 'const a = <img alt="Lasagne" src={src} />;', errors: error },
    { code: 'const a = <input placeholder="Es. Lasagne" />;', errors: error },
    { code: 'const a = <Sheet title="Menu" />;', errors: error },
  ],
});
