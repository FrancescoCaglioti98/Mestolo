import { describe, expect, it } from 'vitest';

import { itemKey, splitWords, summary, tagChips, visibleTags } from './format';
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

  describe('tag chips and "Altri" (FIX-21)', () => {
    const inUse = ['pesce', 'forno', 'veloce', 'estate', 'zuppa'];

    it('closed: the most used and the selected ones; the rest is counted behind "Altri"', () => {
      expect(tagChips(inUse, [], 2, false)).toEqual({ tags: ['pesce', 'forno'], others: 3 });
      // A selected tag beyond the limit stays in view and is not counted twice.
      expect(tagChips(inUse, ['zuppa'], 2, false)).toEqual({ tags: ['pesce', 'forno', 'zuppa'], others: 2 });
    });

    it('open: every tag of the recipe book, in the same order whatever is selected', () => {
      expect(tagChips(inUse, [], 2, true)).toEqual({ tags: inUse, others: 3 });
      // Selecting a tag while open does not move any chip; the count follows the selection.
      expect(tagChips(inUse, ['estate'], 2, true)).toEqual({ tags: inUse, others: 2 });
      // A selected tag no recipe uses any more stays reachable, at the end.
      expect(tagChips(inUse, ['vecchio'], 2, true).tags).toEqual([...inUse, 'vecchio']);
    });

    it('no "Altri" when every tag fits or is already shown', () => {
      expect(tagChips(inUse, [], 5, false)).toEqual({ tags: inUse, others: 0 });
      expect(tagChips(['pesce', 'forno', 'veloce'], ['veloce'], 2, false).others).toBe(0);
      expect(tagChips([], [], 12, false)).toEqual({ tags: [], others: 0 });
    });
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
