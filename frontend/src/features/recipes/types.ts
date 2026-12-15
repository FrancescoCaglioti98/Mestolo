/**
 * Shapes of the recipe book API (docs/API.md, "Ricette (T10)").
 */
import type { DisplayQuantity } from '../../lib/quantity';

/** Category codes (D5), in the order of `GET /api/recipes/categories`. Names: `recipes:categories.*`. */
export type Category = string;
export type Difficulty = 'easy' | 'medium' | 'hard';
export const DIFFICULTIES: readonly Difficulty[] = ['easy', 'medium', 'hard'];

/** Names of a catalog entry recognized in a line. */
export interface IngredientRef {
  id: string;
  name_it: string;
  name_en: string;
}

export interface RecipeSummary {
  id: number;
  title: string;
  category: Category;
  tags: string[];
  servings: number;
  prep_min: number | null;
  cook_min: number | null;
  total_min: number | null;
  difficulty: Difficulty | null;
  photo_url: string | null;
  is_favorite: boolean;
  to_try: boolean;
  times_cooked: number;
  last_cooked_on: string | null;
}

/** The text of a line without its amount (`AmountSplit` of `app/domain/scaling.py`). */
export interface AmountSplit {
  label: string;
  amount_first: boolean;
  keeps_unit: boolean;
}

export interface RecipeLine {
  id: number;
  position: number;
  group: string;
  raw_text: string;
  quantity: number | null;
  unit: string | null;
  ingredient_id: string | null;
  ingredient: IngredientRef | null;
  note: string;
  optional: boolean;
  display: DisplayQuantity | null;
  scaled: boolean;
  split: AmountSplit | null;
}

export interface RecipeStep {
  id: number;
  position: number;
  group: string;
  text: string;
}

export interface RecipeStats {
  times_cooked: number;
  last_cooked_on: string | null;
  liked: number;
  disliked: number;
  stars_avg: number | null;
  stars_count: number;
}

export interface Recipe extends RecipeSummary {
  notes: string;
  source_url: string | null;
  to_try_since: string | null;
  language: string;
  created_at: string;
  updated_at: string;
  shown_servings: number;
  ingredients: RecipeLine[];
  steps: RecipeStep[];
  ingredients_text: string;
  steps_text: string;
  stats: RecipeStats;
  /** Planned meals from today on that become empty if the recipe is deleted. */
  future_meals: number;
}

/** Body of `POST`/`PUT /api/recipes`: ingredients and steps as pasted text. */
export interface RecipeInput {
  title: string;
  category: Category;
  tags: string[];
  servings: number;
  prep_min: number | null;
  cook_min: number | null;
  difficulty: Difficulty | null;
  notes: string;
  ingredients_text: string;
  steps_text: string;
  /** Written by the import from a link (T12); `null` for a recipe written by hand. */
  source_url?: string | null;
  language?: 'it' | 'en';
}

/** Quick filters of the list (`GET /api/recipes`), combined with AND. */
export interface RecipeFilters {
  q: string;
  favorite: boolean;
  to_try: boolean;
  quick: boolean;
  never_cooked: boolean;
  category: Category | null;
}

/** The boolean quick filters, in the order of the chips. */
export const FLAG_FILTERS = ['favorite', 'to_try', 'quick', 'never_cooked'] as const;
export type FlagFilter = (typeof FLAG_FILTERS)[number];

/** A line of the live preview (`POST /api/ingredients/parse`). */
export interface ParsedLine {
  group: string;
  raw_text: string;
  quantity: number | null;
  unit: string | null;
  ingredient_id: string | null;
  ingredient: IngredientRef | null;
  note: string;
  optional: boolean;
  /** The quantity to show, rounded by the server like the recipe page (FIX-26); `null` without quantity. */
  display: DisplayQuantity | null;
}

/** A catalog entry from `GET /api/ingredients?q=` (only the fields the editor uses). */
export interface CatalogIngredient extends IngredientRef {
  synonyms_it: string[];
  synonyms_en: string[];
}

export interface AliasResult {
  name: string;
  ingredient_id: string | null;
  lines_updated: number;
}
