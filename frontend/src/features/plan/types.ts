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
  /** Proponimi (T25): the draft is shown by T25, T21 only keeps the field. */
  draft_recipe_id: number | null;
  draft_reasons: unknown[];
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
