import { describe, expect, it } from 'vitest';

import i18n from '../../lib/i18n';
import { ApiError } from '../../lib/api';
import type { IndicativeQuantity } from '../../lib/quantity';
import { itemName, itemsToBuy, quantitiesText, shoppingErrorText, mealUseText } from './format';
import type { ShoppingItem, ShoppingList } from './types';

const t = i18n.getFixedT('it');

function item(key: string, section: ShoppingItem['section'] = 'buy'): ShoppingItem {
  return {
    key,
    label: key,
    name_en: null,
    ingredient_id: null,
    aisle: 'other',
    section,
    quantity: [],
    needed: [],
    prefill: null,
    uses: [],
    manual_ids: [],
    need_amount: null,
    units: ['piece'],
    purchase: null,
  };
}

const FOUR: IndicativeQuantity = {
  kind: 'count',
  display: { amount: 4, unit: 'piece', whole: 4, fraction: null, exact: null },
  package_size: null,
};
const ABOUT_20_G: IndicativeQuantity = {
  kind: 'about',
  display: { amount: 20, unit: 'g', whole: 20, fraction: null, exact: null },
  package_size: null,
};

describe('shopping format', () => {
  it('names an item in the UI language with a capital letter', () => {
    expect(itemName({ label: 'zucchine', name_en: 'zucchini' }, 'it')).toBe('Zucchine');
    expect(itemName({ label: 'zucchine', name_en: 'zucchini' }, 'en')).toBe('Zucchini');
    expect(itemName({ label: 'erbette di campo', name_en: null }, 'en')).toBe('Erbette di campo');
  });

  it('joins the quantities of an item', () => {
    expect(quantitiesText(t, [FOUR, ABOUT_20_G], 'it')).toBe('4 + circa 20 g');
    expect(quantitiesText(t, [], 'it')).toBe('');
  });

  it('says which meal uses an item and how much', () => {
    const use = {
      slot_id: 1,
      date: '2027-10-05',
      meal: 'dinner' as const,
      recipe_title: 'Risotto',
      amounts: [{ amount: 400, unit: 'g', whole: 400, fraction: null, exact: null }],
      to_taste: false,
    };
    expect(mealUseText(t, use, 'it')).toBe('Risotto (mar 5 · cena) 400 g');
    expect(mealUseText(t, { ...use, amounts: [], to_taste: true }, 'it')).toBe('Risotto (mar 5 · cena) q.b.');
  });

  it('offers "Controlla" without an answer first, then the items to buy', () => {
    const list: ShoppingList = {
      check: [item('rice', 'check')],
      aisles: [{ aisle: 'produce', items: [item('zucchini')] }, { aisle: 'dairy', items: [item('milk')] }],
      cart: [item('bread', 'cart')],
      bulk_purchase: true,
    };
    expect(itemsToBuy(list).map((i) => i.key)).toEqual(['rice', 'zucchini', 'milk']);
  });

  it('translates the error codes of the API', () => {
    const error = new ApiError(409, { detail: { code: 'item_not_in_list', params: { key: 'x' } } });
    expect(shoppingErrorText(t, error)).toBe(t('shopping:errors.item_not_in_list'));
    expect(shoppingErrorText(t, new ApiError(500, 'boom'))).toBe(t('shopping:saveError'));
    expect(shoppingErrorText(t, new ApiError(400, { detail: { code: 'unknown_code' } }))).toBe(
      t('shopping:saveError'),
    );
  });
});
