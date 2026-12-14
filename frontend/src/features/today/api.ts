/**
 * Data of the home "Oggi" (docs/API.md, "Home Oggi (T51)").
 *
 * - The home is read with one query (`GET /api/home?today=`), under `queryKeys.today`
 *   (like the meal cards of T50, `cardKeys`).
 * - Its answers go through the pantry route (`POST /api/pantry/product/events`): an
 *   urgent question with `source: "question"`, "aggiungi alla spesa" of a stock as
 *   `running_low`. Every mutation calls `invalidateKitchen` (CLAUDE.md, "Cache").
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { apiGet, apiSend } from '../../lib/api';
import { invalidateKitchen, queryKeys } from '../../lib/queryKeys';
import { localToday } from '../../lib/today';
import type { HomeData, QuestionAnswer } from './types';

export const homeKeys = {
  all: [...queryKeys.today, 'home'] as const,
  day: (today: string) => [...queryKeys.today, 'home', today] as const,
};

function eventPath(key: string): string {
  return `/pantry/product/events?${new URLSearchParams({ today: localToday(), key }).toString()}`;
}

export function useHome() {
  const today = localToday();
  return useQuery({
    queryKey: homeKeys.day(today),
    queryFn: () => apiGet<HomeData>(`/home?${new URLSearchParams({ today }).toString()}`),
  });
}

function usePantryAnswer<TInput>(send: (input: TInput) => Promise<unknown>) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: send,
    // Awaited: the question stays disabled until the home is read again.
    onSettled: () => invalidateKitchen(queryClient),
  });
}

/** One tap on an urgent question: Abbastanza / Sta finendo / Finito. */
export function useAnswerQuestion() {
  return usePantryAnswer(({ key, answer }: { key: string; answer: QuestionAnswer }) =>
    apiSend('POST', eventPath(key), { type: answer, source: 'question' }),
  );
}

/** "Aggiungi alla spesa" of a stock: it becomes "sta finendo" (it stays in the pantry). */
export function useAddStockToList() {
  return usePantryAnswer((key: string) => apiSend('POST', eventPath(key), { type: 'running_low' }));
}
