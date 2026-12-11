/**
 * Data of the pantry (docs/API.md, "Dispensa (T31)"): queries and mutations.
 *
 * - Every route gets `?today=` = the browser's local date (`localToday`, CLAUDE.md "Date").
 * - A product is addressed by its `item_key` in the `key` query parameter.
 * - Every mutation calls `invalidateKitchen`: the shopping list, the home and the cards
 *   follow the pantry (CLAUDE.md, "Cache").
 */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { apiGet, apiSend } from '../../lib/api';
import { invalidateKitchen, queryKeys } from '../../lib/queryKeys';
import { localToday } from '../../lib/today';
import type {
  AddProductInput,
  CatalogEntry,
  PantryData,
  PantryEventInput,
  PantryItem,
  ProductPatch,
} from './types';

export const pantryKeys = {
  all: queryKeys.pantry,
  page: (today: string) => [...queryKeys.pantry, 'page', today] as const,
  catalogSearch: (q: string) => [...queryKeys.catalog, 'pantry-search', q] as const,
};

function withToday(path: string, params: Record<string, string> = {}): string {
  return `${path}?${new URLSearchParams({ today: localToday(), ...params }).toString()}`;
}

export function usePantry() {
  const today = localToday();
  return useQuery({
    queryKey: pantryKeys.page(today),
    queryFn: () => apiGet<PantryData>(`/pantry?${new URLSearchParams({ today }).toString()}`),
  });
}

/** Catalog entries for "Aggiungi" (`GET /api/ingredients?q=`); nothing for an empty query. */
export function useCatalogSearch(q: string) {
  const query = q.trim();
  return useQuery({
    queryKey: pantryKeys.catalogSearch(query),
    queryFn: () =>
      apiGet<{ items: CatalogEntry[] }>(`/ingredients?${new URLSearchParams({ q: query, limit: '8' }).toString()}`),
    select: (data) => data.items,
    enabled: query.length > 0,
    staleTime: Infinity,
    placeholderData: keepPreviousData,
  });
}

function useKitchenMutation<TInput>(send: (input: TInput) => Promise<PantryItem | null>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: send,
    onSettled: () => invalidateKitchen(queryClient),
  });
}

export function useAddProduct() {
  return useKitchenMutation((input: AddProductInput) =>
    apiSend<PantryItem>('POST', withToday('/pantry/products'), input),
  );
}

export function usePantryEvent(key: string) {
  return useKitchenMutation((input: PantryEventInput) =>
    apiSend<PantryItem>('POST', withToday('/pantry/product/events', { key }), input),
  );
}

export function usePatchProduct(key: string) {
  return useKitchenMutation((patch: ProductPatch) =>
    apiSend<PantryItem>('PATCH', withToday('/pantry/product', { key }), patch),
  );
}

export function useConfirmStock() {
  return useKitchenMutation((ingredientId: string) =>
    apiSend<PantryItem>('POST', withToday('/pantry/stock-proposal/confirm'), { ingredient_id: ingredientId }),
  );
}

export function useCloseProposal() {
  return useKitchenMutation(async () => {
    await apiSend<string>('POST', withToday('/pantry/stock-proposal/close'));
    return null;
  });
}
