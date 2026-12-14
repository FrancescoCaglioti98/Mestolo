import { describe, expect, it } from 'vitest';

import { itemKey, splitWords, summary, visibleTags } from './format';
import type { WeekWishes } from './types';

describe('wishes format', () => {
  it('splits words on commas and drops duplicates like the server', () => {
    expect(splitWords(['pesce', ' Al  forno, PESCE ,', 'caffè', 'caffe'])).toEqual(['pesce', 'Al forno', 'caffè']);
  });

  it('builds the key of a text as the server normalizes it', () => {
    expect(itemKey('  Erbette   di Càmpo ')).toBe('erbette di campo');
  });

  it('offers the most used tags plus the selected ones', () => {
    expect(visibleTags(['pesce', 'forno', 'veloce'], ['veloce', 'estate'], 2)).toEqual(['pesce', 'forno', 'veloce', 'estate']);
  });

  it('summarizes every wish of the week in one line', () => {
    const wishes: WeekWishes = {
      week_start: '2027-09-06',
      tags: ['pesce'],
      words: ['al forno'],
      ingredients: [{ key: 'zucchini', ingredient_id: 'zucchini', text: '', name_it: 'zucchina', name_en: 'zucchini' }],
      from_pantry: [
        {
          key: 'mozzarella',
          ingredient_id: 'mozzarella',
          text: '',
          name_it: 'mozzarella',
          name_en: 'mozzarella',
          reason: 'expiring_soon',
          until: '2027-09-08',
        },
      ],
    };
    expect(summary(wishes, 'it')).toBe('pesce · al forno · Zucchina · Mozzarella');
    expect(summary({ ...wishes, tags: [], words: [], ingredients: [], from_pantry: [] }, 'it')).toBe('');
  });
});
