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
import type { CardRef, DetailsPatch, MealCard, Verdict } from './types';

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

/**
 * The API path of a card: `/cards/{slot_id}` for a meal of the plan (T50),
 * `/cooking/sessions/{id}/card` for the final card of a cooking outside the plan (T52).
 */
export function cardPath(card: CardRef): string {
  if (card.session_id != null) return `/cooking/sessions/${card.session_id}/card`;
  return `/cards/${card.slot_id}`;
}

/** The DOM id of a card (`31` or `session-5`). */
export function cardId(card: CardRef): string {
  return card.session_id != null ? `session-${card.session_id}` : String(card.slot_id);
}

function useCardMutation<TInput>(send: (input: TInput) => Promise<MealCard | null>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: send,
    onSettled: () => invalidateKitchen(queryClient),
  });
}

export function useVerdict(card: CardRef) {
  return useCardMutation((verdict: Verdict) =>
    apiSend<MealCard>('PUT', withToday(`${cardPath(card)}/verdict`), {
      verdict,
    }),
  );
}

export function useCardDetails(card: CardRef) {
  return useCardMutation((patch: DetailsPatch) =>
    apiSend<MealCard>('PATCH', withToday(`${cardPath(card)}/details`), patch),
  );
}

/** A fresh chip: `finished: true` marks the product finished, `false` undoes the tap. */
export function useFreshFinished(card: CardRef) {
  return useCardMutation(({ key, finished }: { key: string; finished: boolean }) =>
    apiSend<MealCard>(finished ? 'POST' : 'DELETE', withToday(`${cardPath(card)}/fresh/finished`, { key })),
  );
}

export function useDismissCard(card: CardRef) {
  return useCardMutation(async () => {
    await apiSend<string>('POST', withToday(`${cardPath(card)}/dismiss`));
    return null;
  });
}
