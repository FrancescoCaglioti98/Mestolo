/**
 * Shapes of the plan API (docs/API.md, "Piano (T20)").
 */

export type Meal = 'lunch' | 'dinner';
export const MEALS: readonly Meal[] = ['lunch', 'dinner'];

/** `empty` (Proponimi may fill it) · `recipe` · `leftover` · `free` · `out`. */
export type SlotKind = 'empty' | 'recipe' | 'leftover' | 'free' | 'out';

/** Why a leftover slot needs attention (it is never emptied silently). */
export type LeftoverIssue = 'origin_changed' | 'origin_skipped' | 'not_enough_servings';

export interface SlotRecipe {
  id: number;
  title: string;
  category: string;
  photo_url: string | null;
  total_min: number | null;
  /** Deleted from the recipe book: the title is still shown, without a link. */
  deleted: boolean;
}

export interface MealRef {
  date: string;
  meal: Meal;
}

export interface SlotLeftovers {
  /** Servings that remain after the people at the table and the linked leftovers. */
  spare_servings: number;
  /** Last day the leftovers can be eaten. */
  until: string;
  /** Where "Metti negli avanzi" puts them in one tap; `null` = no suitable slot. */
  target: MealRef | null;
  slot_ids: number[];
}

export interface Slot {
  id: number;
  date: string;
  meal: Meal;
  kind: SlotKind;
  recipe: SlotRecipe | null;
  people: number;
  guest_names: string[];
  servings: number;
  skipped: boolean;
  cooked_at: string | null;
  done: boolean;
  can_skip: boolean;
  leftovers: SlotLeftovers | null;
  leftover_of: (MealRef & { slot_id: number }) | null;
  leftover_issue: LeftoverIssue | null;
  /** Proponimi: the draft as stored (raw); the UI shows `draft`. */
  draft_recipe_id: number | null;
  draft_reasons: unknown[];
  /** The Proponimi draft to show: only on an empty slot from today on (docs/API.md, T25). */
  draft: SlotDraft | null;
}

/** Codes of the positive reasons of a draft (the "perché" chip). */
export type DraftReasonCode =
  | 'to_try'
  | 'wish'
  | 'uses_ingredient'
  | 'favorite'
  | 'liked'
  | 'not_cooked_lately'
  | 'never_cooked';

/** A reason of a draft: a code and its parameters (the UI writes the sentence). */
export interface DraftReason {
  code: DraftReasonCode | string;
  params: {
    wish?: string;
    ingredient_id?: string;
    name_it?: string;
    name_en?: string;
    text?: string;
    days?: number;
  };
}

/** A recipe proposed by Proponimi for an empty slot, not accepted yet. */
export interface SlotDraft {
  recipe: SlotRecipe;
  /** At most 2, only positive. */
  reasons: DraftReason[];
}

export interface ProposeResult {
  outcome: 'proposed' | 'no_empty_slots' | 'no_recipes';
  proposed: number;
  week: Week;
}

export interface ChangeDraftResult {
  outcome: 'proposed' | 'no_other_proposal';
  slot: Slot;
}

export interface AcceptDraftsResult {
  accepted: number;
  week: Week;
}

export interface DiscardDraftsResult {
  discarded: number;
  week: Week;
}

export interface Week {
  week_start: string;
  /** 14 slots: Monday lunch, Monday dinner, …, Sunday dinner. */
  slots: Slot[];
}

/** Body of `PATCH /api/plan/slots/{id}`: only the keys to change. */
export interface SlotChanges {
  kind?: 'empty' | 'recipe' | 'free' | 'out';
  recipe_id?: number;
  people?: number;
  servings?: number;
  guest_names?: string[];
  skipped?: boolean;
}

export interface SlotChangeResult {
  slot: Slot;
  /** Leftover slots linked to this meal that now have a `leftover_issue` (never emptied). */
  flagged_leftovers: Slot[];
}

export interface LeftoversResult {
  /** The leftover slot. */
  slot: Slot;
  /** The origin, with its `leftovers` updated. */
  origin: Slot;
}

export interface PastWeek {
  week_start: string;
  meals: number;
  titles: string[];
}

export interface RepeatResult {
  copied: number;
  leftovers_copied: number;
  week: Week;
}
