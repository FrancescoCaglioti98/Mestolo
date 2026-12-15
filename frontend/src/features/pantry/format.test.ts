import { describe, expect, it } from 'vitest';

import i18n from '../../lib/i18n';
import { ApiError } from '../../lib/api';
import {
  catalogUnits,
  isExpired,
  parseAmount,
  productName,
  productUnits,
  saveErrorMessage,
  shownEstimate,
  stateChip,
} from './format';
import type { CatalogEntry, PantryItem, ShownEstimate } from './types';

function item(overrides: Partial<PantryItem> = {}): PantryItem {
  return {
    item_key: 'rice',
    ingredient_id: 'rice',
    name_it: 'riso',
    name_en: 'rice',
    tab: 'long_life',
    kind: 'long_life',
    is_stock: false,
    unit: 'g',
    amount: 500,
    shown: { amount: 500, unit: 'g', whole: 500, fraction: null, exact: null, below: false },
    level: 0.5,
    confidence: 'high',
    status: 'ok',
    stock_state: 'ok',
    answer: null,
    reasons: [],
    expires_on: null,
    expiring_soon: false,
    last_purchase_on: null,
    usual_package: null,
    ...overrides,
  };
}

describe('shownEstimate', () => {
  const shown = (amount: number, unit: string, extra: Partial<ShownEstimate> = {}): ShownEstimate => ({
    amount,
    unit,
    whole: Math.floor(amount),
    fraction: null,
    exact: null,
    below: false,
    ...extra,
  });

  it('shows the amount rounded down by the server as it is, never rounding it again (FIX-20)', () => {
    const it_ = i18n.getFixedT('it');
    expect(shownEstimate(it_, shown(130, 'g'), 'it')).toBe('circa 130 g'); // estimate 136 g
    expect(shownEstimate(it_, shown(420, 'ml'), 'it')).toBe('circa 420 ml'); // estimate 425 ml
    expect(shownEstimate(it_, shown(1.05, 'kg'), 'it')).toBe('circa 1,05 kg');
    expect(shownEstimate(i18n.getFixedT('en'), shown(1.05, 'kg'), 'en')).toBe('about 1.05 kg');
  });

  it('says "meno di" for an estimate below the first step, never 0 or "finito"', () => {
    const half = shown(0.5, 'piece', { whole: 0, fraction: '1/2', below: true });
    expect(shownEstimate(i18n.getFixedT('it'), half, 'it')).toBe('meno di ½');
    expect(shownEstimate(i18n.getFixedT('en'), half, 'en')).toBe('less than ½');
    expect(shownEstimate(i18n.getFixedT('it'), shown(0.1, 'g', { below: true }), 'it')).toBe('meno di 0,1 g');
  });
});

describe('stateChip', () => {
  it('says "finito" only for the explicit answer of the server', () => {
    expect(stateChip(item({ status: 'finito', answer: 'finished' })).key).toBe('finished');
    // An estimate at zero is "basso" (low), never "finito" (PIANO.md §4.8, rule 10).
    expect(stateChip(item({ status: 'basso', amount: 0 }))).toEqual({ key: 'low', tone: 'warning' });
  });

  it('says "da controllare" when the estimate is no longer trusted, even if still "ok"', () => {
    expect(stateChip(item({ confidence: 'low' }))).toEqual({ key: 'check', tone: 'warning' });
    expect(stateChip(item({ kind: 'fresh', status: 'incerto' })).key).toBe('uncertain');
  });

  it('shows running low, unknown, at home and ok', () => {
    expect(stateChip(item({ is_stock: true, stock_state: 'running_low', status: 'basso' })).key).toBe(
      'runningLow',
    );
    expect(stateChip(item({ status: 'sconosciuto' })).key).toBe('unknown');
    expect(stateChip(item({ kind: 'fresh', status: 'in_casa' }))).toEqual({ key: 'atHome', tone: 'success' });
    expect(stateChip(item())).toEqual({ key: 'ok', tone: 'success' });
  });
});

describe('units of a typed quantity', () => {
  const entry = (overrides: Partial<CatalogEntry>): CatalogEntry => ({
    id: 'x',
    name_it: 'x',
    name_en: 'x',
    default_unit: 'g',
    piece_weight_g: null,
    usual_package: null,
    ...overrides,
  });

  it('offers pieces only with a known weight per piece and packs only with a usual pack', () => {
    expect(catalogUnits(entry({ piece_weight_g: 125 }))).toEqual(['g', 'piece']);
    expect(catalogUnits(entry({ usual_package: { amount: 1000, unit: 'g' } }))).toEqual(['g', 'pack']);
    expect(catalogUnits(entry({ default_unit: 'piece', piece_weight_g: 55 }))).toEqual(['piece']);
    expect(productUnits(item({ usual_package: { amount: 250, unit: 'g' } }))).toEqual(['g', 'pack']);
    expect(productUnits(item({ unit: 'ml' }))).toEqual(['ml']);
  });

  it('reads amounts with a comma or a dot, and refuses zero and text', () => {
    expect(parseAmount('1,5')).toBe(1.5);
    expect(parseAmount(' 250 ')).toBe(250);
    expect(parseAmount('0')).toBeNull();
    expect(parseAmount('')).toBeNull();
    expect(parseAmount('due')).toBeNull();
  });
});

describe('names, expiry and errors', () => {
  it('capitalizes names (text products are stored lowercase) in the UI language', () => {
    expect(productName({ name_it: 'erbette di campo', name_en: 'erbette di campo' }, 'it')).toBe(
      'Erbette di campo',
    );
    expect(productName({ name_it: 'riso', name_en: 'rice' }, 'en')).toBe('Rice');
  });

  it('knows when the expiry date has passed', () => {
    expect(isExpired(item({ expires_on: '2027-02-11' }), '2027-02-12')).toBe(true);
    expect(isExpired(item({ expires_on: '2027-02-12' }), '2027-02-12')).toBe(false);
    expect(isExpired(item(), '2027-02-12')).toBe(false);
  });

  it('translates a known error code and falls back to a generic message', () => {
    const t = i18n.getFixedT('it');
    const body = { detail: { code: 'quantity_not_convertible', params: { unit: 'pack', product_unit: 'g' } } };
    expect(saveErrorMessage(new ApiError(400, body), t)).toBe(t('pantry:errors.quantity_not_convertible'));
    expect(saveErrorMessage(new ApiError(500, 'boom'), t)).toBe(t('pantry:saveError'));
  });
});
