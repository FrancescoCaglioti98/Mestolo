/**
 * Data of the meal cards (docs/API.md, "Card dei pasti e valutazioni (T50)").
 *
 * - The cards are home data: their keys start with `queryKeys.today`.
 * - Every route gets `?today=` = the browser's local date (`localToday`).
 * - Every mutation calls `invalidateKitchen`: a verdict changes the recipe statistics,
 *   a fresh product finished changes the pantry and the shopping list (CLAUDE.md "Cache").
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { apiGet, apiSend } from '../../lib/api';
import { invalidateKitchen, queryKeys } from '../../lib/queryKeys';
import { localToday } from '../../lib/today';
import type { DetailsPatch, MealCard, Verdict } from './types';

export const cardKeys = {
  all: [...queryKeys.today, 'cards'] as const,
  list: (today: string) => [...queryKeys.today, 'cards', today] as const,
};

function withToday(path: string, params: Record<string, string> = {}): string {
  return `${path}?${new URLSearchParams({ today: localToday(), ...params }).toString()}`;
}

/** The open cards of the meals just done, the most recent first. */
export function useMealCards() {
  const today = localToday();
  return useQuery({
    queryKey: cardKeys.list(today),
    queryFn: () => apiGet<{ cards: MealCard[] }>(withToday('/cards')),
    select: (data) => data.cards,
  });
}

function useCardMutation<TInput>(send: (input: TInput) => Promise<MealCard | null>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: send,
    onSettled: () => invalidateKitchen(queryClient),
  });
}

export function useVerdict(slotId: number) {
  return useCardMutation((verdict: Verdict) =>
    apiSend<MealCard>('PUT', withToday(`/cards/${slotId}/verdict`), {
      verdict,
    }),
  );
}

export function useCardDetails(slotId: number) {
  return useCardMutation((patch: DetailsPatch) =>
    apiSend<MealCard>('PATCH', withToday(`/cards/${slotId}/details`), patch),
  );
}

/** A fresh chip: `finished: true` marks the product finished, `false` undoes the tap. */
export function useFreshFinished(slotId: number) {
  return useCardMutation(({ key, finished }: { key: string; finished: boolean }) =>
    apiSend<MealCard>(finished ? 'POST' : 'DELETE', withToday(`/cards/${slotId}/fresh/finished`, { key })),
  );
}

export function useDismissCard(slotId: number) {
  return useCardMutation(async () => {
    await apiSend<string>('POST', withToday(`/cards/${slotId}/dismiss`));
    return null;
  });
}
