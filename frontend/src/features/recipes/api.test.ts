import { describe, expect, it } from 'vitest';

import { EMPTY_FILTERS, filtersFromParams, filtersToParams, hasNoFilters, listQuery } from './api';

describe('filters of the list', () => {
  it('round-trip through the page URL with only the active ones', () => {
    const filters = { ...EMPTY_FILTERS, q: 'zucchine', favorite: true, quick: true, category: 'first_course' };
    const params = filtersToParams(filters);
    expect(params.toString()).toBe('q=zucchine&favorite=1&quick=1&category=first_course');
    expect(filtersFromParams(params)).toEqual(filters);
    expect(hasNoFilters(filtersFromParams(new URLSearchParams()))).toBe(true);
  });

  it('become the API query with the client day', () => {
    expect(listQuery('2026-12-14', { ...EMPTY_FILTERS, q: '  zucchine ', to_try: true, never_cooked: true })).toBe(
      'today=2026-12-14&q=zucchine&to_try=true&never_cooked=true',
    );
    expect(listQuery('2026-12-14', EMPTY_FILTERS)).toBe('today=2026-12-14');
  });
});
