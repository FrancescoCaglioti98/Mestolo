/**
 * Data of the barcode (docs/API.md, "Codice a barre (T32)").
 *
 * - The lookup is asked once per code read (never while typing): `useBarcodeLookup`
 *   returns a function, cached under the pantry prefix, so `invalidateKitchen` refreshes
 *   it after an add (an unknown code named by hand is then "found").
 * - The add is a pantry mutation: it calls `invalidateKitchen` (CLAUDE.md, "Cache").
 */
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useCallback } from 'react';

import { apiGet, apiSend } from '../../lib/api';
import { invalidateKitchen, queryKeys } from '../../lib/queryKeys';
import { localToday } from '../../lib/today';
import type { AddProductInput, PantryItem } from '../pantry/types';
import type { BarcodeLookup } from './types';

export const barcodeKeys = {
  code: (code: string) => [...queryKeys.pantry, 'barcode', code] as const,
};

export function useBarcodeLookup() {
  const queryClient = useQueryClient();
  return useCallback(
    (code: string) =>
      queryClient.fetchQuery({
        queryKey: barcodeKeys.code(code),
        queryFn: () => apiGet<BarcodeLookup>(`/barcodes/${encodeURIComponent(code)}`),
        retry: false,
      }),
    [queryClient],
  );
}

export function useAddByBarcode() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ code, body }: { code: string; body: AddProductInput }) =>
      apiSend<PantryItem>(
        'POST',
        `/barcodes/${encodeURIComponent(code)}/pantry?${new URLSearchParams({ today: localToday() }).toString()}`,
        body,
      ),
    onSettled: () => invalidateKitchen(queryClient),
  });
}
