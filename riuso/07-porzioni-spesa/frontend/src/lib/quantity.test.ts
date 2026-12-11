import { describe, expect, it } from 'vitest';

import i18n from './i18n';
import { formatAmount, formatNumber, formatQuantity, type DisplayQuantity } from './quantity';

const q = (amount: number, unit: string, extra: Partial<DisplayQuantity> = {}): DisplayQuantity => ({
  amount,
  unit,
  whole: Math.floor(amount),
  fraction: null,
  exact: null,
  ...extra,
});

describe('quantity formatting (numbers and unit codes from the server)', () => {
  it('uses the decimal separator of the language', () => {
    expect(formatNumber(1.25, 'it')).toBe('1,25');
    expect(formatNumber(1.25, 'en')).toBe('1.25');
    expect(formatNumber(340, 'it')).toBe('340');
  });

  it('shows vulgar fractions for spoons and countable units', () => {
    expect(formatAmount(q(2.5, 'tbsp', { fraction: '1/2' }), 'it')).toBe('2½');
    expect(formatAmount(q(0.25, 'tsp', { whole: 0, fraction: '1/4' }), 'it')).toBe('¼');
    expect(formatAmount(q(0.75, 'tsp', { whole: 0, fraction: '3/4' }), 'it')).toBe('¾');
    expect(formatAmount(q(1.25, 'kg'), 'it')).toBe('1,25');
  });

  it('names the unit in Italian and English, singular up to 1', async () => {
    const it = i18n.getFixedT('it');
    expect(formatQuantity(it, q(340, 'g'), 'it')).toBe('340 g');
    expect(formatQuantity(it, q(1.25, 'kg'), 'it')).toBe('1,25 kg');
    expect(formatQuantity(it, q(2.5, 'tbsp', { fraction: '1/2' }), 'it')).toBe('2½ cucchiai');
    expect(formatQuantity(it, q(0.5, 'tsp', { whole: 0, fraction: '1/2' }), 'it')).toBe('½ cucchiaino');
    expect(formatQuantity(it, q(1, 'clove'), 'it')).toBe('1 spicchio');
    expect(formatQuantity(it, q(3, 'clove'), 'it')).toBe('3 spicchi');
    await i18n.loadLanguages('en');
    const en = i18n.getFixedT('en');
    expect(formatQuantity(en, q(1.5, 'l'), 'en')).toBe('1.5 l');
    expect(formatQuantity(en, q(2, 'bunch'), 'en')).toBe('2 bunches');
  });

  it('shows pieces as a number, with the exact value when rounded up', () => {
    const it = i18n.getFixedT('it');
    expect(formatQuantity(it, q(2, 'piece', { exact: 1.5 }), 'it')).toBe('2 (1,5)');
    expect(formatQuantity(it, q(3, 'piece'), 'it')).toBe('3');
    expect(formatQuantity(it, q(2, 'clove', { exact: 1.5 }), 'it')).toBe('2 (1,5) spicchi');
  });

  it('leaves out the unit when the text of the line already names it', () => {
    const it = i18n.getFixedT('it');
    expect(formatQuantity(it, q(2, 'pack'), 'it', { withUnit: false })).toBe('2');
    expect(formatQuantity(it, q(2, 'pack'), 'it')).toBe('2 confezioni');
  });

  it('shows an unknown unit code as the number alone', () => {
    expect(formatQuantity(i18n.getFixedT('it'), q(2, 'barrel'), 'it')).toBe('2');
  });
});
