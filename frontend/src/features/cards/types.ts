/** Meal cards and ratings (docs/API.md, "Card dei pasti e valutazioni (T50)"). */

export type Verdict = 'liked' | 'disliked';
export type Effort = 'easy' | 'right' | 'too_complex';

export interface CardDetails {
  stars: number | null;
  effort: Effort | null;
  notes: string | null;
  make_again: boolean | null;
}

export interface FreshChip {
  item_key: string;
  name_it: string;
  name_en: string;
  /** Marked finished from a card: shown selected, a tap undoes it. */
  finished: boolean;
}

export interface MealCard {
  /** The id of the plan slot of the meal: the id of the card (`null` for a cooking outside the plan). */
  slot_id: number | null;
  /**
   * The final card of a cooking outside the plan (T52, docs/API.md "Modalità cottura"):
   * the id of its session; absent or `null` for the card of a meal of the plan.
   */
  session_id?: number | null;
  date: string;
  /** `null` for a cooking outside the plan (neither lunch nor dinner). */
  meal: 'lunch' | 'dinner' | null;
  recipe: {
    id: number;
    title: string;
    photo_url: string | null;
    deleted: boolean;
  };
  open: boolean;
  /** First day the card is no longer shown. */
  expires_on: string;
  verdict: Verdict | null;
  details: CardDetails;
  fresh: FreshChip[];
}

export type DetailsPatch = Partial<CardDetails>;

/** What addresses a card: its plan slot or, for a cooking outside the plan, its session. */
export type CardRef = Pick<MealCard, 'slot_id' | 'session_id'>;
