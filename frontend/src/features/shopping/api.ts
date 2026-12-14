/**
 * Data of the shopping list (docs/API.md, "Lista della spesa (T41)"): queries and mutations.
 *
 * - Every route that depends on the day gets `?today=` = the browser's local date.
 * - The list is derived by the server at every read: there is nothing to "generate".
 * - Every mutation answers with the updated list (shown at once) and calls
 *   `invalidateKitchen`: the pantry, the plan and the home follow the list (CLAUDE.md, "Cache").
 * - The mutations share the scope `shopping`: they run one after the other, so a late
 *   answer never overwrites a newer list on the screen.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { apiGet, apiSend } from '../../lib/api';
import { invalidateKitchen, queryKeys } from '../../lib/queryKeys';
import { localToday } from '../../lib/today';
import type { CheckAnswer, ShoppingList, TypedQuantity } from './types';

export const shoppingKeys = {
  all: queryKeys.shopping,
  list: (today: string) => [...queryKeys.shopping, 'list', today] as const,
  aisles: [...queryKeys.shopping, 'aisles'] as const,
};

const SCOPE = { id: 'shopping' };

function withToday(path: string, today: string): string {
  return `${path}?${new URLSearchParams({ today }).toString()}`;
}

export function useShoppingList() {
  const today = localToday();
  return useQuery({
    queryKey: shoppingKeys.list(today),
    queryFn: () => apiGet<ShoppingList>(withToday('/shopping', today)),
  });
}

/** A mutation of the list: the answer is the new list; then every kitchen query is stale. */
function useListMutation<TInput>(send: (input: TInput, today: string) => Promise<ShoppingList>) {
  const queryClient = useQueryClient();
  return useMutation({
    scope: SCOPE,
    mutationFn: (input: TInput) => send(input, localToday()),
    onSuccess: (list) => queryClient.setQueryData(shoppingKeys.list(localToday()), list),
    onSettled: () => invalidateKitchen(queryClient),
  });
}

export function useTick() {
  return useListMutation((input: { key: string; quantity?: TypedQuantity }, today) =>
    apiSend<ShoppingList>('POST', withToday('/shopping/cart', today), input),
  );
}

export function useUpdatePurchase() {
  return useListMutation((input: { cartId: number; quantity: TypedQuantity | null }, today) =>
    apiSend<ShoppingList>('PATCH', withToday(`/shopping/cart/${input.cartId}`, today), {
      quantity: input.quantity,
    }),
  );
}

export function useUndoTick() {
  return useListMutation((cartId: number, today) =>
    apiSend<ShoppingList>('DELETE', withToday(`/shopping/cart/${cartId}`, today)),
  );
}

export function useBulkPurchase() {
  return useListMutation((keys: string[], today) =>
    apiSend<ShoppingList>('POST', withToday('/shopping/bulk-purchase', today), {
      items: keys.map((key) => ({ key })),
    }),
  );
}

export function useAnswerCheck() {
  return useListMutation((input: { key: string; answer: CheckAnswer }, today) =>
    apiSend<ShoppingList>('POST', withToday('/shopping/check', today), input),
  );
}

export function useAddManual() {
  return useListMutation((label: string, today) =>
    apiSend<ShoppingList>('POST', withToday('/shopping/manual', today), { label }),
  );
}

export function useRemoveManual() {
  return useListMutation((id: number, today) =>
    apiSend<ShoppingList>('DELETE', withToday(`/shopping/manual/${id}`, today)),
  );
}

export function useMoveItem() {
  return useListMutation((input: { key: string; aisle: string }, today) =>
    apiSend<ShoppingList>('PUT', withToday('/shopping/aisle-overrides', today), input),
  );
}

export function useAisles(enabled: boolean) {
  return useQuery({
    queryKey: shoppingKeys.aisles,
    queryFn: () => apiGet<{ aisles: string[] }>('/shopping/aisles'),
    select: (data) => data.aisles,
    enabled,
  });
}

/** The new order of the aisles: the list changes too (it is grouped in that order). */
export function useReorderAisles() {
  const queryClient = useQueryClient();
  return useMutation({
    scope: SCOPE,
    mutationFn: (order: string[]) => apiSend<{ aisles: string[] }>('PUT', '/shopping/aisles', { order }),
    onSuccess: (data) => queryClient.setQueryData(shoppingKeys.aisles, data),
    onSettled: () => invalidateKitchen(queryClient),
  });
}
