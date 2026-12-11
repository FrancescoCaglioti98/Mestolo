import { describe, expect, it } from 'vitest';

import i18n from '../../lib/i18n';
import { formatMinutes, groupBySection, shownLine, writtenQuantity } from './format';
import type { RecipeLine } from './types';

const t = i18n.getFixedT('it');

function line(overrides: Partial<RecipeLine>): RecipeLine {
  return {
    id: 1,
    position: 0,
    group: '',
    raw_text: '300 g di farina',
    quantity: 300,
    unit: 'g',
    ingredient_id: 'flour',
    ingredient: { id: 'flour', name_it: 'farina', name_en: 'flour' },
    note: '',
    optional: false,
    display: null,
    scaled: false,
    split: null,
    ...overrides,
  };
}

describe('formatMinutes', () => {
  it.each([
    [25, '25 min'],
    [60, '1 h'],
    [95, '1 h 35 min'],
  ])('%i → %s', (minutes, expected) => {
    expect(formatMinutes(t, minutes)).toBe(expected);
  });
});

describe('groupBySection', () => {
  it('keeps the order and starts a new section at every change of group', () => {
    const sections = groupBySection([
      { group: '', n: 1 },
      { group: 'Base', n: 2 },
      { group: 'Base', n: 3 },
      { group: 'Ripieno', n: 4 },
    ]);
    expect(sections.map((s) => [s.group, s.items.map((i) => i.n)])).toEqual([
      ['', [1]],
      ['Base', [2, 3]],
      ['Ripieno', [4]],
    ]);
  });
});

describe('shownLine', () => {
  it('shows the line as written when the server did not scale it', () => {
    expect(shownLine(t, line({}), 'it')).toEqual({ amount: null, text: '300 g di farina', amountFirst: true });
  });

  it('puts the scaled quantity in place of the written one', () => {
    const scaled = line({
      scaled: true,
      display: { amount: 450, unit: 'g', whole: 450, fraction: null, exact: null },
      split: { label: 'di farina', amount_first: true, keeps_unit: false },
    });
    expect(shownLine(t, scaled, 'it')).toEqual({ amount: '450 g', text: 'di farina', amountFirst: true });
  });

  it('gives the number alone when the label already names what is counted', () => {
    const scaled = line({
      raw_text: 'Uova 3',
      scaled: true,
      display: { amount: 5, unit: 'piece', whole: 5, fraction: null, exact: null },
      split: { label: 'Uova', amount_first: false, keeps_unit: true },
    });
    expect(shownLine(t, scaled, 'it')).toEqual({ amount: '5', text: 'Uova', amountFirst: false });
  });
});

describe('writtenQuantity', () => {
  it('formats what the parser read, nothing for "q.b."', () => {
    expect(writtenQuantity(t, 250, 'g', 'it')).toBe('250 g');
    expect(writtenQuantity(t, 1.5, 'tbsp', 'it')).toBe('1,5 cucchiai');
    expect(writtenQuantity(t, 3, 'piece', 'it')).toBe('3');
    expect(writtenQuantity(t, null, null, 'it')).toBeNull();
  });
});
