import { describe, expect, it } from 'vitest';

import i18n from '../../lib/i18n';
import { draftReasonText } from './proposals';

describe('the "perché" chips of a draft', () => {
  it('writes every reason from its code and parameters, in the UI language', async () => {
    const it_ = i18n.getFixedT('it');
    const reasons = [
      [{ code: 'to_try', params: {} }, 'Da provare'],
      [{ code: 'wish', params: { wish: 'pesce' } }, 'Voglia: pesce'],
      [{ code: 'uses_ingredient', params: { ingredient_id: 'zucchini', name_it: 'zucchina', name_en: 'zucchini' } }, 'Da usare: zucchina'],
      [{ code: 'uses_ingredient', params: { text: 'erbette di campo' } }, 'Da usare: erbette di campo'],
      [{ code: 'favorite', params: {} }, 'Preferita'],
      [{ code: 'liked', params: {} }, 'Ti è piaciuta'],
      [{ code: 'not_cooked_lately', params: { days: 30 } }, 'Non la fai da 30 giorni'],
      [{ code: 'never_cooked', params: {} }, 'Mai provata'],
    ] as const;
    for (const [reason, text] of reasons) expect(draftReasonText(it_, 'it', reason)).toBe(text);
    await i18n.loadLanguages('en');
    const en = i18n.getFixedT('en');
    const zucchini = reasons[2][0];
    expect(draftReasonText(en, 'en', zucchini)).toBe('Use up: zucchini');
    expect(draftReasonText(en, 'en', { code: 'not_cooked_lately', params: { days: 1 } })).toBe('Not made for 1 day');
  });

  it('shows nothing for a code it does not know (never a raw code)', () => {
    expect(draftReasonText(i18n.getFixedT('it'), 'it', { code: 'cooked_recently', params: {} })).toBeNull();
  });
});
