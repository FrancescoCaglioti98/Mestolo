import { useMutation } from '@tanstack/react-query';

import { ApiError, apiSend } from '../../lib/api';
import type { FormState } from '../recipes/editorForm';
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
 * server (no query to invalidate); saving the draft is a `POST /api/recipes` made by
 * the editor, which calls `invalidateCompatibility` like every new recipe.
 */
export function useImportRecipe() {
  return useMutation({
    mutationFn: (url: string) => apiSend<ImportDraft>('POST', '/recipes/import', { url }),
  });
}

/** The problem of a failed import, from the codes of the server. */
export function importProblem(error: unknown): ImportProblem {
  if (!(error instanceof ApiError) || error.status !== 422) return { kind: 'unexpected' };
  const detail = (error.body as { detail?: unknown } | null)?.detail;
  if (!detail || typeof detail !== 'object' || Array.isArray(detail)) return { kind: 'unexpected' };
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
  return { kind: 'unexpected' };
}

/** The editor's fields filled with the draft (the user checks and changes them before saving). */
export function formOfDraft(draft: ImportDraft): FormState {
  return {
    title: draft.title,
    description: draft.description,
    language: draft.language,
    servings: String(draft.servings),
    prep_min: draft.prep_min === null ? '' : String(draft.prep_min),
    cook_min: draft.cook_min === null ? '' : String(draft.cook_min),
    difficulty: null,
    tags: draft.tags.join(', '),
    leftover_days: '2',
    ingredients_text: draft.ingredients_text,
    steps_text: draft.steps_text,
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
