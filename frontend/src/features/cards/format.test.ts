import { describe, expect, it } from 'vitest';

import { ApiError } from '../../lib/api';
import { chipName, errorKey, whenKey } from './format';

describe('card display helpers', () => {
  it('names the day of the meal relative to today', () => {
    expect(whenKey({ date: '2027-11-01', meal: 'dinner' }, '2027-11-02')).toBe('when.dinner_yesterday');
    expect(whenKey({ date: '2027-11-02', meal: 'lunch' }, '2027-11-02')).toBe('when.lunch_today');
    expect(whenKey({ date: '2027-10-30', meal: 'lunch' }, '2027-11-02')).toBe('when.lunch_other');
    // Across the change of daylight saving time (last Sunday of October).
    expect(whenKey({ date: '2027-10-30', meal: 'dinner' }, '2027-10-31')).toBe('when.dinner_yesterday');
    // A cooking outside the plan (T52) has no meal.
    expect(whenKey({ date: '2027-11-02', meal: null }, '2027-11-02')).toBe('when.cooked_today');
  });

  it('capitalizes the product name in the UI language', () => {
    const chip = { name_it: 'basilico', name_en: 'basil' };
    expect(chipName(chip, 'it')).toBe('Basilico');
    expect(chipName(chip, 'en')).toBe('Basil');
  });

  it('tells a card that is gone from any other error', () => {
    const closed = new ApiError(409, {
      detail: { code: 'card_closed', params: { slot_id: 1 } },
    });
    expect(errorKey(closed)).toBe('errors.closed');
    expect(errorKey(new ApiError(404, { detail: { code: 'card_not_found' } }))).toBe('errors.closed');
    expect(errorKey(new ApiError(500, 'boom'))).toBe('errors.save');
    expect(errorKey(new Error('offline'))).toBe('errors.save');
  });
});
