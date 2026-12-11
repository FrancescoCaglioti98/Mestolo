import { describe, expect, it } from 'vitest';

import { addDays, DATA_REGISTRY, dataFor, isMonday, registryProblems } from './data-registry';

describe('registro dei dati degli E2E', () => {
  it('accetta settimane e nomi distinti per spec', () => {
    const registry = {
      'a.spec.ts': { weeks: ['2027-01-04'], names: ['Pasta al pesto'] },
      'b.spec.ts': { weeks: ['2027-02-01'], names: ['Risotto'] },
      'c.spec.ts': { weeks: [], names: [] },
    };
    expect(registryProblems(registry, ['a.spec.ts', 'b.spec.ts', 'c.spec.ts'])).toEqual([]);
  });

  it('rifiuta una settimana o un nome usati da due spec', () => {
    const registry = {
      'a.spec.ts': { weeks: ['2027-01-04'], names: ['Pasta al pesto'] },
      'b.spec.ts': { weeks: ['2027-01-04'], names: ['pasta al PESTO '] },
    };
    expect(registryProblems(registry, ['a.spec.ts', 'b.spec.ts'])).toEqual([
      'week 2027-01-04 used by both a.spec.ts and b.spec.ts',
      'name "pasta al PESTO " used by both a.spec.ts and b.spec.ts',
    ]);
  });

  it('rifiuta spec non registrate, voci senza spec e settimane che non iniziano di lunedì', () => {
    const registry = { 'old.spec.ts': { weeks: ['2027-01-05', '2027-02-30'], names: [] } };
    expect(registryProblems(registry, ['new.spec.ts'])).toEqual([
      'new.spec.ts: spec missing from e2e/support/data-registry.ts',
      'old.spec.ts: registered but the spec does not exist',
      'old.spec.ts: week "2027-01-05" is not a YYYY-MM-DD Monday',
      'old.spec.ts: week "2027-02-30" is not a YYYY-MM-DD Monday',
    ]);
  });

  it('dataFor restituisce la voce della spec o spiega cosa manca', () => {
    expect(dataFor('harness.spec.ts')).toBe(DATA_REGISTRY['harness.spec.ts']);
    expect(() => dataFor('missing.spec.ts')).toThrow(/add the spec to e2e\/support/);
  });

  it('date: lunedì e giorni successivi, anche a cavallo dell’anno', () => {
    expect(isMonday('2027-01-04')).toBe(true);
    expect(isMonday('2027-01-03')).toBe(false);
    expect(isMonday('4 gennaio')).toBe(false);
    expect(addDays('2026-12-28', 6)).toBe('2027-01-03');
    expect(addDays('2027-03-29', -1)).toBe('2027-03-28');
    expect(() => addDays('2027-13-01', 1)).toThrow();
  });
});
