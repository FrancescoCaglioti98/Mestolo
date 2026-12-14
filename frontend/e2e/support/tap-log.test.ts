import { describe, expect, it } from 'vitest';

import { TapLog, WEEK_TAP_BUDGET } from './tap-log';

describe('conteggio dei tocchi (PIANO.md §5.3)', () => {
  it('il budget della settimana tipo è 15', () => {
    expect(WEEK_TAP_BUDGET).toBe(15);
  });

  it('conta tocchi e digitazioni per momento', () => {
    const log = new TapLog();
    log.setMoment('Domenica, pianificazione');
    log.record('tap', 'Proponimi');
    log.record('tap', 'cambia');
    log.setMoment('Al supermercato');
    log.record('type', 'quantità');
    log.record('tap', 'Conferma');
    log.setMoment('Durante la settimana');
    expect(log.total).toBe(4);
    expect(log.tapCount).toBe(3);
    expect(log.byMoment()).toEqual([
      { moment: 'Domenica, pianificazione', count: 2 },
      { moment: 'Al supermercato', count: 2 },
      { moment: 'Durante la settimana', count: 0 },
    ]);
    expect(log.report()).toContain('Totale: 4 (budget 15)');
    expect(log.report()).toContain('  - digitazione: quantità');
    expect(log.report()).toContain('Durante la settimana: 0');
  });

  it('fallisce solo sopra il budget', () => {
    const log = new TapLog();
    for (let i = 0; i < WEEK_TAP_BUDGET; i += 1) log.record('tap', `tocco ${i}`);
    expect(() => log.assertWithinBudget()).not.toThrow();
    log.record('tap', 'uno di troppo');
    expect(() => log.assertWithinBudget()).toThrow(/too many taps: 16 > 15/);
  });

  it('ogni azione contata ha un nome', () => {
    const log = new TapLog();
    expect(() => log.record('tap', ' ')).toThrow();
    expect(() => log.setMoment('')).toThrow();
  });
});
