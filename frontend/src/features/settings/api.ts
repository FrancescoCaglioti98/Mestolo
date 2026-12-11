import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { useToast } from '../../components/ui';
import { apiGet, apiSend } from '../../lib/api';
import i18n, { applyLanguage, type Language } from '../../lib/i18n';
import { invalidateKitchen, queryKeys } from '../../lib/queryKeys';

/** `GET /api/settings` (docs/API.md, "Impostazioni"). */
export interface Settings {
  household_size: number;
  language: Language;
  bring_list: string | null;
  /** Read only: the Bring! credentials are configured on the server. */
  bring_available: boolean;
}

/** Body of `PATCH /api/settings`: only the keys to change. */
export type SettingsChanges = Partial<Pick<Settings, 'household_size' | 'language' | 'bring_list'>>;

export const settingsKey = [...queryKeys.settings] as const;
const updateKey = [...queryKeys.settings, 'update'] as const;

export function useSettings() {
  return useQuery({
    queryKey: settingsKey,
    queryFn: () => apiGet<Settings>('/settings'),
  });
}

/**
 * Save some settings at once (no "Salva" button). The new values show immediately
 * (optimistic update, also for several quick taps on a stepper; a new language is
 * applied to the UI at once) and go back if the server refuses them, with a toast. When the last pending change is done, the
 * settings are read again and every kitchen query is invalidated: the household size
 * is the default of the meals, so plan, shopping and home depend on it.
 */
export function useUpdateSettings() {
  const queryClient = useQueryClient();
  const { toast } = useToast();
  return useMutation({
    mutationKey: updateKey,
    mutationFn: (changes: SettingsChanges) => apiSend<Settings>('PATCH', '/settings', changes),
    onMutate: async (changes) => {
      await queryClient.cancelQueries({ queryKey: settingsKey });
      const previous = queryClient.getQueryData<Settings>(settingsKey);
      if (previous) queryClient.setQueryData<Settings>(settingsKey, { ...previous, ...changes });
      if (changes.language) await applyLanguage(changes.language);
      return { previous };
    },
    onError: async (_error, _changes, context) => {
      if (context?.previous) {
        queryClient.setQueryData(settingsKey, context.previous);
        await applyLanguage(context.previous.language);
      }
      // Translated after the language went back (the hook's `t` may still be the new one).
      toast({ title: i18n.t('settings:saveError'), tone: 'danger' });
    },
    onSettled: async () => {
      // Only the last of several quick changes reads the settings again: an earlier
      // answer must not overwrite a newer optimistic value.
      if (queryClient.isMutating({ mutationKey: updateKey }) > 1) return;
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: settingsKey }),
        invalidateKitchen(queryClient),
      ]);
    },
  });
}
