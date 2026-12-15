/**
 * Data of the typical week (PIANO.md §5.3, step 12 of the acceptance test, T60 and FIX-17),
 * shared by `typical-week.spec.ts` and `data-registry.ts` (pure module: no Playwright, no
 * Node APIs).
 *
 * "Ricettario già popolato, dispensa già avviata" without data built to give a number of
 * items: the spec runs on its own backend (fake Bring! account, empty database) and lives
 * real weeks there. On the Monday of the **warm-up week** it loads the demo data
 * (`backend/app/seed/demo.yaml`: recipes, the dinners of that week and the one before,
 * ratings, a started pantry), plans the week with Proponimi and does the shopping with
 * "Ho fatto la spesa" (through the API, not counted); the meals are counted in silence and
 * the cards ignored. Then the **counted weeks** are walked in the browser one after the
 * other, without and with Bring!: each one starts from the pantry the week before left,
 * and every item of "Controlla prima di uscire", however many, gets its tap.
 */

export interface CountedWeek {
  readonly name: string;
  /** Monday of the planned week (planned on the Sunday before it). */
  readonly monday: string;
  readonly bring: boolean;
}

/** Monday of the warm-up week: the demo data are loaded on this day. */
export const WARM_UP_MONDAY = '2029-01-15';

/** The weeks walked in the browser, in order (each one shops for the next). */
export const COUNTED_WEEKS: readonly CountedWeek[] = [
  { name: 'senza Bring!', monday: '2029-01-22', bring: false },
  { name: 'con Bring!', monday: '2029-01-29', bring: true },
];

/**
 * Mondays of the spec: the week before the warm-up (the demo data place past dinners
 * there), the warm-up week and the counted weeks.
 */
export const TYPICAL_WEEK_MONDAYS: readonly string[] = [
  '2029-01-08',
  WARM_UP_MONDAY,
  ...COUNTED_WEEKS.map((week) => week.monday),
];
