import { useMutation, useQueryClient } from '@tanstack/react-query';

import { apiSend } from '../../lib/api';
import { invalidateKitchen } from '../../lib/queryKeys';
import { localToday } from '../../lib/today';

/** What `POST /api/demo` wrote (docs/API.md, "Dati di esempio"). */
export interface DemoReport {
  recipes: number;
  meals: number;
  ratings: number;
  pantry: number;
}

/**
 * "Carica dati di esempio" (T53): the server loads the demo recipes, the plan of the past
 * week and of this one, the pantry and some ratings, relative to the client's day.
 * Recipes, plan, pantry, list and home all change: every kitchen query is invalidated.
 */
export function useLoadDemo({ onSuccess, onError }: { onSuccess?: () => void; onError?: () => void } = {}) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => apiSend<DemoReport>('POST', `/demo?today=${localToday()}`),
    // Here, not in `mutate`: the button unmounts as soon as the recipe book is not empty.
    onSuccess,
    onError,
    onSettled: () => invalidateKitchen(queryClient),
  });
}
