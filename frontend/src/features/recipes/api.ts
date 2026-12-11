/**
 * Data of the recipe book (docs/API.md, "Ricette (T10)"): queries and mutations.
 *
 * - Every route that returns a recipe gets `?today=` = the browser's local date
 *   (`localToday`, CLAUDE.md "Date").
 * - Every mutation (recipe, flags, photo, deletion, alias) calls `invalidateKitchen`:
 *   plan, shopping, pantry and home depend on the recipes (CLAUDE.md, "Cache").
 * - Keys always start with `queryKeys.recipes` (or `queryKeys.catalog`).
 */
import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryClient,
} from '@tanstack/react-query';

import { ApiError, apiGet, apiSend } from '../../lib/api';
import { invalidateKitchen, queryKeys } from '../../lib/queryKeys';
import { localToday } from '../../lib/today';
import type {
  AliasResult,
  CatalogIngredient,
  FlagFilter,
  ParsedLine,
  Recipe,
  RecipeFilters,
  RecipeInput,
  RecipeSummary,
} from './types';
import { FLAG_FILTERS } from './types';

export const recipeKeys = {
  all: queryKeys.recipes,
  list: (today: string, filters: RecipeFilters) => [...queryKeys.recipes, 'list', today, filters] as const,
  detailOf: (id: number) => [...queryKeys.recipes, 'detail', id] as const,
  detail: (id: number, today: string, servings: number | null) =>
    [...queryKeys.recipes, 'detail', id, today, servings] as const,
  categories: [...queryKeys.recipes, 'categories'] as const,
  tags: [...queryKeys.recipes, 'tags'] as const,
  parse: (text: string) => [...queryKeys.recipes, 'parse', text] as const,
  catalogSearch: (q: string) => [...queryKeys.catalog, 'search', q] as const,
};

// --- filters <-> URL ------------------------------------------------------------------

export const EMPTY_FILTERS: RecipeFilters = {
  q: '',
  favorite: false,
  to_try: false,
  quick: false,
  never_cooked: false,
  category: null,
};

/** Read the filters of the list from the page URL (`/recipes?q=…&favorite=1&category=…`). */
export function filtersFromParams(params: URLSearchParams): RecipeFilters {
  const flags = Object.fromEntries(FLAG_FILTERS.map((flag) => [flag, params.get(flag) === '1'])) as Record<
    FlagFilter,
    boolean
  >;
  return { q: params.get('q') ?? '', ...flags, category: params.get('category') || null };
}

/** The page URL parameters of `filters` (only the active ones). */
export function filtersToParams(filters: RecipeFilters): URLSearchParams {
  const params = new URLSearchParams();
  if (filters.q.trim()) params.set('q', filters.q);
  for (const flag of FLAG_FILTERS) if (filters[flag]) params.set(flag, '1');
  if (filters.category) params.set('category', filters.category);
  return params;
}

/** True if no search and no filter is active. */
export function hasNoFilters(filters: RecipeFilters): boolean {
  return filtersToParams(filters).toString() === '';
}

/** The query string of `GET /api/recipes` for `filters` and `today`. */
export function listQuery(today: string, filters: RecipeFilters): string {
  const params = new URLSearchParams({ today });
  const q = filters.q.trim();
  if (q) params.set('q', q);
  for (const flag of FLAG_FILTERS) if (filters[flag]) params.set(flag, 'true');
  if (filters.category) params.set('category', filters.category);
  return params.toString();
}

// --- queries --------------------------------------------------------------------------

export function useRecipes(filters: RecipeFilters) {
  const today = localToday();
  return useQuery({
    queryKey: recipeKeys.list(today, filters),
    queryFn: () => apiGet<{ items: RecipeSummary[] }>(`/recipes?${listQuery(today, filters)}`),
    select: (data) => data.items,
    // While a new search runs the old results stay, marked "Aggiornamento…" (Lezioni §5).
    placeholderData: keepPreviousData,
  });
}

/** The recipe page; `servings` = the servings to show (`null` = the recipe's own). */
export function useRecipe(id: number, servings: number | null) {
  const today = localToday();
  return useQuery({
    queryKey: recipeKeys.detail(id, today, servings),
    queryFn: () => {
      const params = new URLSearchParams({ today });
      if (servings !== null) params.set('servings', String(servings));
      return apiGet<Recipe>(`/recipes/${id}?${params.toString()}`);
    },
    placeholderData: keepPreviousData,
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 1,
  });
}

export function useCategories() {
  return useQuery({
    queryKey: recipeKeys.categories,
    queryFn: () => apiGet<{ items: string[] }>('/recipes/categories'),
    select: (data) => data.items,
    staleTime: Infinity,
  });
}

export function useTags() {
  return useQuery({
    queryKey: recipeKeys.tags,
    queryFn: () => apiGet<{ items: string[] }>('/recipes/tags'),
    select: (data) => data.items,
  });
}

/** Live preview of the recognition of pasted ingredients (`text` already debounced). */
export function useParsePreview(text: string) {
  return useQuery({
    queryKey: recipeKeys.parse(text),
    queryFn: () => apiSend<{ lines: ParsedLine[] }>('POST', '/ingredients/parse', { text }),
    select: (data) => data.lines,
    enabled: text.trim() !== '',
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
}

/** Catalog entries for the correction of a line (`GET /api/ingredients?q=`). */
export function useCatalogSearch(q: string, enabled: boolean) {
  return useQuery({
    queryKey: recipeKeys.catalogSearch(q),
    queryFn: () =>
      apiGet<{ items: CatalogIngredient[] }>(`/ingredients?${new URLSearchParams({ q, limit: '20' }).toString()}`),
    select: (data) => data.items,
    enabled,
    placeholderData: keepPreviousData,
    staleTime: Infinity,
  });
}

// --- mutations ------------------------------------------------------------------------

/** What to do with the photo when saving the editor. */
export type PhotoChange =
  | { kind: 'keep' }
  | { kind: 'set'; file: Blob; /** Object URL of the file, for the preview. */ previewUrl: string }
  | { kind: 'remove' }
  /** The image downloaded by the import from a link (T12), attached after saving. */
  | { kind: 'imported'; token: string; previewUrl: string };

/** Error code of a failed photo upload (`photo_too_large`, `unsupported_photo_type`, …). */
export function errorCode(error: unknown): string | null {
  if (!(error instanceof ApiError)) return null;
  const detail = (error.body as { detail?: unknown } | null)?.detail;
  if (detail && typeof detail === 'object' && 'code' in detail && typeof detail.code === 'string') {
    return detail.code;
  }
  return null;
}

async function uploadPhoto(id: number, file: Blob): Promise<void> {
  // The body is the image file itself (raw bytes, not multipart: docs/API.md, "Foto").
  const response = await fetch(`/api/recipes/${id}/photo`, { method: 'PUT', body: file });
  if (!response.ok) {
    const body: unknown = response.headers.get('content-type')?.includes('application/json')
      ? await response.json()
      : await response.text();
    throw new ApiError(response.status, body);
  }
}

export interface SaveResult {
  recipe: Recipe;
  /** Code of the photo error, if the recipe was saved but its photo was not. */
  photoError: string | null;
}

/** Create (`id` undefined) or replace a recipe, then apply the photo change. */
export function useSaveRecipe() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({
      id,
      input,
      photo,
    }: {
      id?: number;
      input: RecipeInput;
      photo: PhotoChange;
    }): Promise<SaveResult> => {
      const query = `today=${localToday()}`;
      const recipe =
        id === undefined
          ? await apiSend<Recipe>('POST', `/recipes?${query}`, input)
          : await apiSend<Recipe>('PUT', `/recipes/${id}?${query}`, input);
      let photoError: string | null = null;
      try {
        if (photo.kind === 'set') await uploadPhoto(recipe.id, photo.file);
        if (photo.kind === 'remove') await apiSend<void>('DELETE', `/recipes/${recipe.id}/photo`);
        if (photo.kind === 'imported') {
          await apiSend<{ photo_url: string }>('PUT', `/recipes/${recipe.id}/photo/import`, { token: photo.token });
        }
      } catch (error) {
        photoError = errorCode(error) ?? 'photo_failed';
      }
      return { recipe, photoError };
    },
    onSettled: () => invalidateKitchen(queryClient),
  });
}

type FlagChanges = Partial<Pick<Recipe, 'is_favorite' | 'to_try'>>;

function patchCachedRecipe(queryClient: QueryClient, id: number, changes: FlagChanges) {
  queryClient.setQueriesData<Recipe>({ queryKey: recipeKeys.detailOf(id) }, (recipe) =>
    recipe ? { ...recipe, ...changes } : recipe,
  );
}

/**
 * "Preferita" and "Da provare": the new value shows at once (optimistic), goes back if
 * the server refuses it; then every kitchen query is invalidated.
 */
export function usePatchRecipe(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (changes: FlagChanges) =>
      apiSend<Recipe>('PATCH', `/recipes/${id}?today=${localToday()}`, changes),
    onMutate: async (changes) => {
      await queryClient.cancelQueries({ queryKey: recipeKeys.detailOf(id) });
      const cached = queryClient.getQueriesData<Recipe>({ queryKey: recipeKeys.detailOf(id) })[0]?.[1];
      const before: FlagChanges = {};
      if (cached && changes.is_favorite !== undefined) before.is_favorite = cached.is_favorite;
      if (cached && changes.to_try !== undefined) before.to_try = cached.to_try;
      patchCachedRecipe(queryClient, id, changes);
      return { before };
    },
    onError: (_error, _changes, context) => {
      if (context) patchCachedRecipe(queryClient, id, context.before);
    },
    onSettled: () => invalidateKitchen(queryClient),
  });
}

export function useDeleteRecipe(id: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => apiSend<void>('DELETE', `/recipes/${id}?today=${localToday()}`),
    onSuccess: async () => {
      queryClient.removeQueries({ queryKey: recipeKeys.detailOf(id) });
      await invalidateKitchen(queryClient);
    },
  });
}

/**
 * Correct the recognition of a line: the choice becomes an alias for every recipe
 * (`PUT /api/ingredients/aliases?today=`); the preview and the saved recipes follow,
 * the meals already cooked keep the old dose (D11).
 */
export function useSaveAlias() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: { line: string; ingredient_id: string | null }) =>
      apiSend<AliasResult>('PUT', `/ingredients/aliases?today=${localToday()}`, body),
    onSuccess: () => invalidateKitchen(queryClient),
  });
}
