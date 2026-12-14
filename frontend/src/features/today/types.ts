/** Data of the home "Oggi" (docs/API.md, "Home Oggi (T51)"). */

export type HomeMealKind = 'recipe' | 'leftover';

export interface HomeMeal {
  slot_id: number;
  meal: 'lunch' | 'dinner';
  kind: HomeMealKind;
  recipe: { id: number; title: string; photo_url: string | null; deleted: boolean };
  /** "Cucina ora" is offered. */
  can_cook: boolean;
}

export interface ProductNames {
  item_key: string;
  name_it: string;
  name_en: string;
}

export type QuestionReason = 'needed_soon' | 'rhythm_due' | 'estimate_zero';

export interface UrgentQuestion extends ProductNames {
  reason: QuestionReason;
}

/** The answers of an urgent question = pantry event types (source `question`). */
export type QuestionAnswer = 'enough' | 'running_low' | 'finished';

export interface ExpiringProduct extends ProductNames {
  expires_on: string;
}

export interface StockLine extends ProductNames {
  last_purchase_on: string | null;
  /** The shopping list already buys it. */
  in_list: boolean;
}

export interface HomeData {
  meals: HomeMeal[];
  questions: UrgentQuestion[];
  expiring: ExpiringProduct[];
  /** Monday of the plan week "Proponimi qualcosa che li usa" opens. */
  proposal_week: string;
  stock: StockLine[];
}
