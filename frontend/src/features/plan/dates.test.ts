import { describe, expect, it } from 'vitest';

import { addDays, formatWeek, isMondayDay, mondayOf, weekDays } from './dates';

describe('plan dates', () => {
  it('finds the Monday of any day, across months, years and DST', () => {
    expect(mondayOf('2026-12-14')).toBe('2026-12-14');
    expect(mondayOf('2026-12-20')).toBe('2026-12-14');
    expect(mondayOf('2027-01-01')).toBe('2026-12-28');
    expect(mondayOf('2027-03-28')).toBe('2027-03-22'); // DST starts in Europe on this Sunday
  });

  it('moves by whole days and lists the 7 days of a week', () => {
    expect(addDays('2027-03-27', 1)).toBe('2027-03-28');
    expect(addDays('2027-03-28', 1)).toBe('2027-03-29');
    expect(addDays('2026-12-14', -7)).toBe('2026-12-07');
    expect(weekDays('2026-12-28')).toEqual([
      '2026-12-28',
      '2026-12-29',
      '2026-12-30',
      '2026-12-31',
      '2027-01-01',
      '2027-01-02',
      '2027-01-03',
    ]);
  });

  it('accepts only real Mondays as ?week=', () => {
    expect(isMondayDay('2026-12-14')).toBe(true);
    expect(isMondayDay('2026-12-15')).toBe(false);
    expect(isMondayDay('2026-02-30')).toBe(false);
    expect(isMondayDay('lunedì')).toBe(false);
  });

  it('names a week as a range', () => {
    expect(formatWeek('2026-12-14', 'it')).toBe('14–20 dicembre');
    expect(formatWeek('2026-12-28', 'it')).toBe('28 dicembre – 3 gennaio');
    // English puts the month first: never "14–December 20".
    expect(formatWeek('2026-12-14', 'en')).toBe('December 14–20');
    expect(formatWeek('2026-12-28', 'en')).toBe('December 28 – January 3');
  });
});
