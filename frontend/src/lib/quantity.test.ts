import { describe, expect, it } from 'vitest';

import i18n from './i18n';
import {
  formatAmount,
  formatIndicative,
  formatNumber,
  formatQuantity,
  type DisplayQuantity,
  type IndicativeQuantity,
} from './quantity';

const q = (amount: number, unit: string, extra: Partial<DisplayQuantity> = {}): DisplayQuantity => ({
  amount,
  unit,
  whole: Math.floor(amount),
  fraction: null,
  exact: null,
  ...extra,
});

const ind = (
  kind: IndicativeQuantity['kind'],
  display: DisplayQuantity,
  packageSize: number | null = null,
): IndicativeQuantity => ({ kind, display, package_size: packageSize });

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

  it('names the unit in Italian and English, singular up to 1', () => {
    const it = i18n.getFixedT('it');
    expect(formatQuantity(it, q(340, 'g'), 'it')).toBe('340 g');
    expect(formatQuantity(it, q(1.25, 'kg'), 'it')).toBe('1,25 kg');
    expect(formatQuantity(it, q(2.5, 'tbsp', { fraction: '1/2' }), 'it')).toBe('2½ cucchiai');
    expect(formatQuantity(it, q(0.5, 'tsp', { whole: 0, fraction: '1/2' }), 'it')).toBe('½ cucchiaino');
    expect(formatQuantity(it, q(1, 'clove'), 'it')).toBe('1 spicchio');
    expect(formatQuantity(it, q(3, 'clove'), 'it')).toBe('3 spicchi');
    const en = i18n.getFixedT('en');
    expect(formatQuantity(en, q(1.5, 'l'), 'en')).toBe('1.5 l');
    expect(formatQuantity(en, q(2, 'bunch'), 'en')).toBe('2 bunches');
  });

  it('names cups and containers (FIX-22: "1 tazza", "1 scatola", never a bare number)', () => {
    const it = i18n.getFixedT('it');
    expect(formatQuantity(it, q(0.5, 'cup', { whole: 0, fraction: '1/2' }), 'it')).toBe('½ tazza');
    expect(formatQuantity(it, q(2, 'cup'), 'it')).toBe('2 tazze');
    expect(formatIndicative(it, ind('count', q(1, 'can')), 'it')).toBe('1 scatola');
    expect(formatIndicative(it, ind('count', q(2, 'jar')), 'it')).toBe('2 vasetti');
    const en = i18n.getFixedT('en');
    expect(formatIndicative(en, ind('about', q(1, 'cup')), 'en')).toBe('about 1 cup');
    expect(formatQuantity(en, q(2, 'can'), 'en')).toBe('2 cans');
  });

  it('shows pieces as a number, with the exact value when rounded up', () => {
    const it = i18n.getFixedT('it');
    expect(formatQuantity(it, q(2, 'piece', { exact: 1.5 }), 'it')).toBe('2 (1,5)');
    expect(formatQuantity(it, q(3, 'piece'), 'it')).toBe('3');
    expect(formatQuantity(it, q(2, 'clove', { exact: 1.5 }), 'it')).toBe('2 (1,5) spicchi');
  });

  it('leaves out the unit when asked, and for an unknown unit code', () => {
    const it = i18n.getFixedT('it');
    expect(formatQuantity(it, q(2, 'pack'), 'it', { withUnit: false })).toBe('2');
    expect(formatQuantity(it, q(2, 'pack'), 'it')).toBe('2 confezioni');
    expect(formatQuantity(it, q(2, 'barrel'), 'it')).toBe('2');
  });
});

describe('indicative quantities of the shopping list (PIANO.md §4.6)', () => {
  it('says "circa" for rounded weights and volumes', () => {
    const it = i18n.getFixedT('it');
    expect(formatIndicative(it, ind('about', q(20, 'g')), 'it')).toBe('circa 20 g');
    expect(formatIndicative(it, ind('about', q(1.25, 'kg')), 'it')).toBe('circa 1,25 kg');
    const en = i18n.getFixedT('en');
    expect(formatIndicative(en, ind('about', q(300, 'ml')), 'en')).toBe('about 300 ml');
  });

  it('counts purchase units and pieces, and shows a whole amount as it is', () => {
    const it = i18n.getFixedT('it');
    expect(formatIndicative(it, ind('count', q(1, 'bunch')), 'it')).toBe('1 mazzetto');
    expect(formatIndicative(it, ind('count', q(2, 'head')), 'it')).toBe('2 teste');
    expect(formatIndicative(it, ind('count', q(4, 'piece')), 'it')).toBe('4');
    expect(formatIndicative(it, ind('amount', q(1, 'kg')), 'it')).toBe('1 kg');
  });

  it('names packs with their size, singular and plural', () => {
    const it = i18n.getFixedT('it');
    expect(formatIndicative(it, ind('packages', q(1, 'pack'), 6), 'it')).toBe('1 confezione da 6');
    expect(formatIndicative(it, ind('packages', q(2, 'pack'), 6), 'it')).toBe('2 confezioni da 6');
    const en = i18n.getFixedT('en');
    expect(formatIndicative(en, ind('packages', q(1, 'pack'), 10), 'en')).toBe('1 pack of 10');
    // Without a size the packs are still counted.
    expect(formatIndicative(it, ind('packages', q(2, 'pack')), 'it')).toBe('2 confezioni');
  });
});
