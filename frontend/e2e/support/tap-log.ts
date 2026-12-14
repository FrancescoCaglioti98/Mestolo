/**
 * Counting the taps asked by Mestolo (PIANO.md §5.3, step 12 of §6): the pure part,
 * unit-tested with Vitest. The browser part is `taps.ts`.
 *
 * Counted: every tap and every typing the user must do (filling a field counts once).
 * Not counted: opening the app and the navigation entries (§5.3).
 */

/** Budget of a typical week (14 meals, one shop): the acceptance test fails above it. */
export const WEEK_TAP_BUDGET = 15;

export type ActionKind = 'tap' | 'type';

export interface CountedAction {
  readonly moment: string;
  readonly kind: ActionKind;
  readonly label: string;
}

export interface MomentTotal {
  readonly moment: string;
  readonly count: number;
}

/** Moment used until `setMoment` is called. */
export const DEFAULT_MOMENT = '-';

export class TapLog {
  private readonly entries: CountedAction[] = [];
  /** Moments in the order they were started (a moment with no action counts 0). */
  private readonly moments: string[] = [];
  private current = DEFAULT_MOMENT;

  /** Start a moment of §5.3 ("Domenica, pianificazione", "Al supermercato", ...). */
  setMoment(moment: string): void {
    if (moment.trim() === '') throw new Error('a moment needs a name');
    this.current = moment;
    if (!this.moments.includes(moment)) this.moments.push(moment);
  }

  record(kind: ActionKind, label: string): void {
    if (label.trim() === '') throw new Error('every counted action needs a label');
    this.entries.push({ moment: this.current, kind, label });
  }

  get actions(): readonly CountedAction[] {
    return this.entries;
  }

  get total(): number {
    return this.entries.length;
  }

  /** Number of `tap` actions (the browser checks them against the real pointer events). */
  get tapCount(): number {
    return this.entries.filter((entry) => entry.kind === 'tap').length;
  }

  /**
   * Totals per moment, in the order the moments were first started or used; a started
   * moment without actions counts 0 ("Durante la settimana: 0", §5.3).
   */
  byMoment(): MomentTotal[] {
    const totals = new Map<string, number>(this.moments.map((moment) => [moment, 0]));
    for (const entry of this.entries) {
      totals.set(entry.moment, (totals.get(entry.moment) ?? 0) + 1);
    }
    return [...totals].map(([moment, count]) => ({ moment, count }));
  }

  /** Human-readable table (attached to the Playwright report). */
  report(budget = WEEK_TAP_BUDGET): string {
    const lines: string[] = [];
    for (const { moment, count } of this.byMoment()) {
      lines.push(`${moment}: ${count}`);
      for (const entry of this.entries.filter((e) => e.moment === moment)) {
        lines.push(`  - ${entry.kind === 'tap' ? 'tocco' : 'digitazione'}: ${entry.label}`);
      }
    }
    lines.push(`Totale: ${this.total} (budget ${budget})`);
    return lines.join('\n');
  }

  /** Throws (with the report) if the total is above `budget`. */
  assertWithinBudget(budget = WEEK_TAP_BUDGET): void {
    if (this.total > budget) {
      throw new Error(`too many taps: ${this.total} > ${budget}\n${this.report(budget)}`);
    }
  }
}
