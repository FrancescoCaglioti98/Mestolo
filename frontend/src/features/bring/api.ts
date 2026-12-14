/**
 * Bring! (T43, docs/API.md "Bring! (T43)"): the lists of the account and "Invia a Bring!".
 *
 * Sending changes nothing in Mestolo (one way, PIANO.md §4.12), so it does not call
 * `invalidateKitchen`; only a `409 shopping_list_changed` reads the list again, so the
 * page shows what would be sent now.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { ApiError, apiGet, apiSend } from '../../lib/api';
import { queryKeys } from '../../lib/queryKeys';
import { localToday } from '../../lib/today';

export interface BringList {
  /** Bring!'s `listUuid`: the value saved in the `bring_list` setting. */
  id: string;
  name: string;
}

/** One item of "Invia a Bring!": the list key and the texts shown on the page. */
export interface BringItem {
  key: string;
  name: string;
  spec: string;
}

export interface SendResult {
  sent: number;
  list: BringList;
}

export const bringKeys = {
  /** Under the settings: the lists are read by the settings menu. */
  lists: [...queryKeys.settings, 'bring-lists'] as const,
};

/** The lists of the account (only while the settings menu shows the Bring! row). */
export function useBringLists(enabled: boolean) {
  return useQuery({
    queryKey: bringKeys.lists,
    queryFn: () => apiGet<{ lists: BringList[] }>('/bring/lists'),
    select: (data) => data.lists,
    enabled,
    retry: false,
  });
}

export function useSendToBring() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (items: BringItem[]) =>
      apiSend<SendResult>('POST', `/bring/send?${new URLSearchParams({ today: localToday() }).toString()}`, {
        items,
      }),
    onError: async (error) => {
      if (error instanceof ApiError && error.status === 409) {
        await queryClient.invalidateQueries({ queryKey: queryKeys.shopping });
      }
    },
  });
}
