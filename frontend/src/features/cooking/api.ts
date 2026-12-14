/**
 * Data of the cooking mode (docs/API.md, "Modalità cottura (T52)").
 *
 * - Every route gets `?today=` = the browser's local date (`localToday`).
 * - The only write is the end of the cooking (`useFinishCooking`): it calls
 *   `invalidateKitchen` (the meal becomes "fatto": plan, pantry, shopping, home and the
 *   recipe statistics change). The answers on the final card are the card hooks of
 *   `features/cards/api.ts`, which invalidate the kitchen too.
 * - The plan meal is plan data (`queryKeys.plan`), the final card home data
 *   (`queryKeys.today`, like every card).
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { apiGet, apiSend } from '../../lib/api';
import { invalidateKitchen, queryKeys } from '../../lib/queryKeys';
import { localToday } from '../../lib/today';
import { cardPath } from '../cards/api';
import type { CardRef } from '../cards/types';
import type { CookingCard, FinishInput, PlanMealSlot } from './types';

export const cookingKeys = {
  planMeal: (recipeId: number, today: string) => [...queryKeys.plan, 'cooking-meal', recipeId, today] as const,
  finalCard: (ref: CardRef, today: string) =>
    [...queryKeys.today, 'cards', 'final', ref.session_id ?? null, ref.slot_id ?? null, today] as const,
};

function withToday(path: string): string {
  return `${path}?${new URLSearchParams({ today: localToday() }).toString()}`;
}

/** The meal of today's plan this cooking belongs to (`null`: outside the plan). */
export function usePlanMeal(recipeId: number) {
  const today = localToday();
  return useQuery({
    queryKey: cookingKeys.planMeal(recipeId, today),
    queryFn: () =>
      apiGet<{ slot: PlanMealSlot | null }>(
        `/cooking/plan-meal?${new URLSearchParams({ today, recipe_id: String(recipeId) }).toString()}`,
      ),
    select: (data) => data.slot,
  });
}

/** "Fine": the meal is cooked; the answer is the final card (put in the cache). */
export function useFinishCooking() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: FinishInput) => apiSend<CookingCard>('POST', withToday('/cooking/finish'), input),
    onSuccess: (card) => queryClient.setQueryData(cookingKeys.finalCard(card, localToday()), card),
    onSettled: () => invalidateKitchen(queryClient),
  });
}

/** The final card after the cooking (the card of the plan meal or of the session). */
export function useFinalCard(ref: CardRef) {
  const today = localToday();
  return useQuery({
    queryKey: cookingKeys.finalCard(ref, today),
    queryFn: () => apiGet<CookingCard>(withToday(cardPath(ref))),
  });
}
