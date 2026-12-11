/**
 * Values of the recipe editor and their conversion to the API body (pure).
 * The import from a link (T12) fills the same values from its draft.
 */
import type { Difficulty, Recipe, RecipeInput } from './types';

/** Servings of a new recipe written by hand (the same default as the import, riuso/05). */
export const DEFAULT_SERVINGS = 2;
/** Upper bound of `prep_min`/`cook_min` (docs/API.md: 0–1440). */
export const MAX_MINUTES = 1440;

export interface RecipeFormValues {
  title: string;
  category: string | null;
  tags: string[];
  servings: number;
  /** Minutes as typed (empty = not given). */
  prep_min: string;
  cook_min: string;
  difficulty: Difficulty | null;
  notes: string;
  ingredients_text: string;
  steps_text: string;
  /** Kept as they are (set by the import, T12). */
  source_url: string | null;
  language?: 'it' | 'en';
}

export type FormField = 'title' | 'category' | 'prep_min' | 'cook_min';
export type FormErrors = Partial<Record<FormField, string>>;

export const EMPTY_FORM: RecipeFormValues = {
  title: '',
  category: null,
  tags: [],
  servings: DEFAULT_SERVINGS,
  prep_min: '',
  cook_min: '',
  difficulty: null,
  notes: '',
  ingredients_text: '',
  steps_text: '',
  source_url: null,
};

/** The editor values of a saved recipe. */
export function formOfRecipe(recipe: Recipe): RecipeFormValues {
  return {
    title: recipe.title,
    category: recipe.category,
    tags: [...recipe.tags],
    servings: recipe.servings,
    prep_min: recipe.prep_min === null ? '' : String(recipe.prep_min),
    cook_min: recipe.cook_min === null ? '' : String(recipe.cook_min),
    difficulty: recipe.difficulty,
    notes: recipe.notes,
    ingredients_text: recipe.ingredients_text,
    steps_text: recipe.steps_text,
    source_url: recipe.source_url,
    language: recipe.language === 'en' ? 'en' : 'it',
  };
}

function minutes(value: string): number | null | undefined {
  const text = value.trim();
  if (text === '') return null;
  if (!/^\d+$/.test(text)) return undefined;
  const number = Number(text);
  return number <= MAX_MINUTES ? number : undefined;
}

/** A tag as the server keeps it (spaces collapsed, lower case): `""` if nothing is left. */
export function cleanTag(tag: string): string {
  return tag.split(/\s+/).filter(Boolean).join(' ').toLocaleLowerCase();
}

/** Add `tag` (cleaned) unless it is empty or already there. */
export function addTag(tags: readonly string[], tag: string): string[] {
  const clean = cleanTag(tag);
  return clean === '' || tags.includes(clean) ? [...tags] : [...tags, clean];
}

/** Error codes (`recipes:editor.*` keys) of the fields that cannot be saved. */
export function validateForm(values: RecipeFormValues): FormErrors {
  const errors: FormErrors = {};
  if (values.title.trim() === '') errors.title = 'titleRequired';
  if (values.category === null) errors.category = 'categoryRequired';
  if (minutes(values.prep_min) === undefined) errors.prep_min = 'minutesInvalid';
  if (minutes(values.cook_min) === undefined) errors.cook_min = 'minutesInvalid';
  return errors;
}

/**
 * The body of `POST`/`PUT /api/recipes` (call after `validateForm` found nothing).
 * `pendingTag` = text still in the tag field: saved as a tag too.
 */
export function toRecipeInput(values: RecipeFormValues, pendingTag = ''): RecipeInput {
  const input: RecipeInput = {
    title: values.title.trim(),
    category: values.category ?? 'other',
    tags: addTag(values.tags, pendingTag),
    servings: values.servings,
    prep_min: minutes(values.prep_min) ?? null,
    cook_min: minutes(values.cook_min) ?? null,
    difficulty: values.difficulty,
    notes: values.notes,
    ingredients_text: values.ingredients_text,
    steps_text: values.steps_text,
    source_url: values.source_url,
  };
  if (values.language) input.language = values.language;
  return input;
}
