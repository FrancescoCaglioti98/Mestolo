/** Types of the import from a URL (`POST /api/recipes/import`, docs/API.md "Import da URL (T14)"). */
import type { RecipeLanguage } from '../recipes/types';

export interface ImportDuplicate {
  id: number;
  title: string;
}

/** The draft read from a web page: nothing is saved, no compatibility is decided. */
export interface ImportDraft {
  source_url: string;
  title: string;
  description: string;
  language: RecipeLanguage;
  servings: number;
  prep_min: number | null;
  cook_min: number | null;
  tags: string[];
  image_url: string | null;
  image_token: string | null;
  image_preview_url: string | null;
  ingredients_text: string;
  steps_text: string;
  duplicates: ImportDuplicate[];
}

/** `params.problem` of `invalid_url`. */
export const URL_PROBLEMS = ['empty', 'too_long', 'scheme', 'no_host', 'credentials', 'malformed'] as const;
export type UrlProblem = (typeof URL_PROBLEMS)[number];

/** `params.reason` of `import_failed`. */
export const IMPORT_FAILURES = [
  'no_recipe',
  'not_html',
  'blocked_address',
  'dns',
  'connection',
  'timeout',
  'too_large',
  'too_many_redirects',
  'http_status',
  'invalid_url',
] as const;
export type ImportFailure = (typeof IMPORT_FAILURES)[number];

/** What went wrong, as the page shows it. */
export type ImportProblem =
  | { kind: 'invalid_url'; problem: UrlProblem | 'unknown' }
  | { kind: 'import_failed'; reason: ImportFailure | 'unknown'; status: number | null }
  | { kind: 'unexpected' };
