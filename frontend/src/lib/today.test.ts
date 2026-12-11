import { describe, expect, it } from 'vitest';

import { localToday, parseDay } from './today';

describe('localToday', () => {
  it('uses the local calendar day, not UTC', () => {
    // 00:30 local time: in UTC (Europe/Rome) it would still be the previous day.
    expect(localToday(new Date(2026, 11, 14, 0, 30))).toBe('2026-12-14');
    expect(localToday(new Date(2027, 0, 3, 23, 59))).toBe('2027-01-03');
  });

  it('round-trips with parseDay', () => {
    expect(localToday(parseDay('2026-02-28'))).toBe('2026-02-28');
  });
});
