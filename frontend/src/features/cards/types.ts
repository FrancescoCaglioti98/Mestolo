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
  /** The id of the plan slot of the meal: the id of the card. */
  slot_id: number;
  date: string;
  meal: 'lunch' | 'dinner';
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
