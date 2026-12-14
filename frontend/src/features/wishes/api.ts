/**
 * Wishes of the week (docs/API.md, "Voglie (T23)"): query and mutation.
 *
 * - Every route gets `?today=` = the browser's local date: the ingredients to use from
 *   the pantry depend on it (CLAUDE.md "Date").
 * - The query lives under `queryKeys.plan`, so `invalidateKitchen` (after a pantry or
 *   plan change) reads the automatic ingredients again.
 * - The mutation shows the change at once (optimistic), runs in series with the other
 *   wish changes and only the last of a burst calls `invalidateKitchen`.
 */
import { keepPreviousData, useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';

import { apiGet, apiSend } from '../../lib/api';
import { invalidateKitchen, queryKeys } from '../../lib/queryKeys';
import { localToday } from '../../lib/today';
import type { CatalogEntry, WeekWishes, WishesInput } from './types';

export const wishesKeys = {
  week: (today: string, monday: string) => [...queryKeys.plan, 'wishes', today, monday] as const,
  catalogSearch: (q: string) => [...queryKeys.catalog, 'wishes-search', q] as const,
};

/** Results of the ingredient search shown under the field. */
export const SEARCH_LIMIT = 5;

function wishesPath(today: string, monday: string): string {
  return `/wishes?${new URLSearchParams({ today, week: monday }).toString()}`;
}

/** The wishes of the week starting on `monday` (`GET /api/wishes`). */
export function useWeekWishes(monday: string, enabled = true) {
  const today = localToday();
  return useQuery({
    queryKey: wishesKeys.week(today, monday),
    queryFn: () => apiGet<WeekWishes>(wishesPath(today, monday)),
    enabled,
  });
}

/** Catalog entries for an ingredient to use (`GET /api/ingredients?q=`). */
export function useIngredientSearch(q: string) {
  const query = q.trim();
  return useQuery({
    queryKey: wishesKeys.catalogSearch(query),
    queryFn: () =>
      apiGet<{ items: CatalogEntry[] }>(
        `/ingredients?${new URLSearchParams({ q: query, limit: String(SEARCH_LIMIT) }).toString()}`,
      ),
    select: (data) => data.items,
    enabled: query.length > 0,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
  });
}

/** The body of `PUT /api/wishes` for the wishes shown on screen. */
export function toInput(wishes: WeekWishes): WishesInput {
  return {
    tags: wishes.tags,
    words: wishes.words,
    ingredients: wishes.ingredients.map((item) =>
      item.ingredient_id !== null ? { ingredient_id: item.ingredient_id } : { text: item.text },
    ),
  };
}

export const wishesMutationKey = [...queryKeys.plan, 'wishes-mutation'] as const;
const WISHES_SCOPE = { id: 'wishes' };

async function settle(queryClient: QueryClient): Promise<void> {
  if (queryClient.isMutating({ mutationKey: wishesMutationKey }) > 1) return;
  await invalidateKitchen(queryClient);
}

/**
 * Save the wishes of the week (`PUT /api/wishes`): `next` is the whole state the user
 * now sees (tags, words, ingredients chosen by hand; `from_pantry` is the server's).
 */
export function usePutWishes(monday: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: wishesMutationKey,
    scope: WISHES_SCOPE,
    mutationFn: (next: WeekWishes) =>
      apiSend<WeekWishes>('PUT', wishesPath(localToday(), monday), toInput(next)),
    onMutate: async (next) => {
      const key = wishesKeys.week(localToday(), monday);
      await queryClient.cancelQueries({ queryKey: key });
      const before = queryClient.getQueryData<WeekWishes>(key);
      queryClient.setQueryData(key, next);
      return { key, before };
    },
    onError: (_error, _next, context) => {
      if (context) queryClient.setQueryData(context.key, context.before);
    },
    onSuccess: (saved, _next, context) => {
      if (queryClient.isMutating({ mutationKey: wishesMutationKey }) <= 1) {
        queryClient.setQueryData(context.key, saved);
      }
    },
    onSettled: () => settle(queryClient),
  });
}
