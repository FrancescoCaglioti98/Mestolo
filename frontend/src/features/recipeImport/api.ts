import { useMutation } from '@tanstack/react-query';

import { ApiError, apiSend } from '../../lib/api';
import { DEFAULT_SERVINGS, type RecipeFormValues } from '../recipes/form';
import {
  IMPORT_FAILURES,
  URL_PROBLEMS,
  type ImportDraft,
  type ImportFailure,
  type ImportProblem,
  type UrlProblem,
} from './types';

/**
 * `POST /api/recipes/import`: read a page into a draft. It changes nothing on the
 * server (no query to invalidate); saving the draft is the `POST /api/recipes` of the
 * editor, which calls `invalidateKitchen` like every new recipe.
 */
export function useImportRecipe() {
  return useMutation({
    mutationFn: (url: string) => apiSend<ImportDraft>('POST', '/recipes/import', { url }),
  });
}

/**
 * The problem of a failed import, from the codes of the server. Anything that is not
 * a refused address (also a server or network error) counts as a failed import: the
 * user goes on with the empty editor, never a dead end.
 */
export function importProblem(error: unknown): ImportProblem {
  const detail = error instanceof ApiError ? (error.body as { detail?: unknown } | null)?.detail : null;
  if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
    const { code, params } = detail as { code?: unknown; params?: Record<string, unknown> };
    if (code === 'invalid_url') {
      const problem = params?.problem;
      return {
        kind: 'invalid_url',
        problem: URL_PROBLEMS.includes(problem as UrlProblem) ? (problem as UrlProblem) : 'unknown',
      };
    }
    if (code === 'import_failed') {
      const reason = params?.reason;
      return {
        kind: 'import_failed',
        reason: IMPORT_FAILURES.includes(reason as ImportFailure) ? (reason as ImportFailure) : 'unknown',
        status: typeof params?.status === 'number' ? params.status : null,
      };
    }
  }
  return { kind: 'import_failed', reason: 'unknown', status: null };
}

/** The editor's values filled with the draft (the user checks them and picks a category). */
export function formOfDraft(draft: ImportDraft): RecipeFormValues {
  return {
    title: draft.title,
    category: null,
    tags: [...draft.tags],
    servings: draft.servings || DEFAULT_SERVINGS,
    prep_min: draft.prep_min === null ? '' : String(draft.prep_min),
    cook_min: draft.cook_min === null ? '' : String(draft.cook_min),
    difficulty: null,
    notes: '',
    ingredients_text: draft.ingredients_text,
    steps_text: draft.steps_text,
    source_url: draft.source_url,
    language: draft.language,
  };
}

/** The host of the page, shown as "from <host>" (the address itself if it cannot be read). */
export function sourceHost(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return url;
  }
}
