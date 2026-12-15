import { describe, expect, it } from 'vitest';

import i18n from '../../lib/i18n';
import { formatMinutes, groupBySection, previewQuantity, shownLine } from './format';
import type { ParsedLine, RecipeLine } from './types';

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

/**
 * A line of the preview as `POST /api/ingredients/parse` returns it: the exact quantity
 * read by the parser and the `display` rounded by the server (`preview_quantity` of
 * `app/domain/scaling.py`, the steps of the recipe page).
 */
function parsed(
  raw_text: string,
  quantity: number | null,
  unit: string | null,
  display: ParsedLine['display'],
  note = '',
): ParsedLine {
  return { group: '', raw_text, quantity, unit, ingredient_id: null, ingredient: null, note, optional: false, display };
}

const shown = (amount: number, unit: string, whole: number, fraction: string | null = null) => ({
  amount,
  unit,
  whole,
  fraction,
  exact: null,
});

describe('previewQuantity', () => {
  it('shows the rounded quantity, never the exact conversion (FIX-26)', () => {
    // 1 lb, 15 oz, 8 oz converted by the parser: the preview reads like the recipe page.
    expect(previewQuantity(t, parsed('1 lb. ground beef', 453.6, 'g', shown(450, 'g', 450)), 'it')).toBe('450 g');
    expect(
      previewQuantity(t, parsed('1 15oz. can diced tomatoes', 425.25, 'g', shown(430, 'g', 430)), 'it'),
    ).toBe('430 g');
    expect(previewQuantity(t, parsed('8 oz. elbow macaroni', 226.8, 'g', shown(230, 'g', 230)), 'it')).toBe('230 g');
    expect(previewQuantity(t, parsed('1 cup milk', 236.6, 'ml', shown(240, 'ml', 240)), 'it')).toBe('240 ml');
    expect(previewQuantity(t, parsed('3 lb potatoes', 1360.8, 'g', shown(1.35, 'kg', 1)), 'it')).toBe('1,35 kg');
  });

  it('shows pieces as a number, spoons with their fraction, the note without a quantity', () => {
    expect(previewQuantity(t, parsed('2 green onions', 2, 'piece', shown(2, 'piece', 2)), 'it')).toBe('2');
    expect(previewQuantity(t, parsed('1 1/2 uova', 1.5, 'piece', shown(1.5, 'piece', 1, '1/2')), 'it')).toBe('1½');
    expect(previewQuantity(t, parsed('1/2 tsp salt', 0.5, 'tsp', shown(0.5, 'tsp', 0, '1/2')), 'it')).toBe(
      '½ cucchiaino',
    );
    expect(previewQuantity(t, parsed('sale q.b.', null, null, null, 'q.b.'), 'it')).toBe('q.b.');
  });
});
