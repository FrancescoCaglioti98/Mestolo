/** Wishes of the week (docs/API.md, "Voglie (T23)"). */

/** An ingredient to use: a catalog entry (`text` empty) or a free text. */
export interface WishIngredient {
  /** Identity of the product (catalog id or normalized text), as in pantry and list. */
  key: string;
  ingredient_id: string | null;
  text: string;
  name_it: string;
  name_en: string;
}

/** An ingredient to use derived from the pantry with today's date (never stored). */
export interface PantryIngredient extends WishIngredient {
  reason: 'expiring_soon' | 'fresh_near_end';
  /** Expiry date, or the day the fresh product becomes uncertain. */
  until: string;
}

export interface WeekWishes {
  week_start: string;
  tags: string[];
  words: string[];
  ingredients: WishIngredient[];
  from_pantry: PantryIngredient[];
}

/** One ingredient of `PUT /api/wishes`: a catalog id or a text. */
export type WishIngredientInput = { ingredient_id: string } | { text: string };

/** Body of `PUT /api/wishes`: the whole state of the week. */
export interface WishesInput {
  tags: string[];
  words: string[];
  ingredients: WishIngredientInput[];
}

/** A catalog entry of the search (`GET /api/ingredients`). */
export interface CatalogEntry {
  id: string;
  name_it: string;
  name_en: string;
}
