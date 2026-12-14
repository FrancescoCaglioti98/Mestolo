/**
 * Data of the weekly plan (docs/API.md, "Piano (T20)"): queries and mutations.
 *
 * - Every route gets `?today=` = the browser's local date (`localToday`, CLAUDE.md "Date").
 * - Every mutation shows the server's answer at once (the changed slots are written into
 *   the cached weeks) and then calls `invalidateKitchen`: shopping list, pantry, home and
 *   recipe statistics depend on the plan (CLAUDE.md, "Cache").
 * - Keys always start with `queryKeys.plan`.
 */
import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';

import { apiGet, apiSend } from '../../lib/api';
import { invalidateKitchen, queryKeys } from '../../lib/queryKeys';
import { localToday } from '../../lib/today';
import type {
  AcceptDraftsResult,
  ChangeDraftResult,
  DiscardDraftsResult,
  LeftoversResult,
  ProposeResult,
  PastWeek,
  RepeatResult,
  Slot,
  SlotChangeResult,
  SlotChanges,
  Week,
} from './types';

export const planKeys = {
  all: queryKeys.plan,
  week: (today: string, monday: string) => [...queryKeys.plan, 'week', today, monday] as const,
  upcoming: (today: string) => [...queryKeys.plan, 'upcoming', today] as const,
  guestNames: [...queryKeys.plan, 'guest-names'] as const,
  pastWeeks: (today: string) => [...queryKeys.plan, 'past-weeks', today] as const,
};

// --- queries --------------------------------------------------------------------------

/** The 14 slots of the week starting on `monday` (`GET /api/plan`). */
export function usePlanWeek(monday: string) {
  const today = localToday();
  return useQuery({
    queryKey: planKeys.week(today, monday),
    queryFn: () => apiGet<Week>(`/plan?${new URLSearchParams({ today, week: monday }).toString()}`),
  });
}

/** The next 14 meals from today ("Aggiungi al piano"). */
export function useUpcoming(enabled = true) {
  const today = localToday();
  return useQuery({
    queryKey: planKeys.upcoming(today),
    queryFn: () => apiGet<{ items: Slot[] }>(`/plan/upcoming?today=${today}`),
    select: (data) => data.items,
    enabled,
  });
}

/** Names already used for guests, most used first (chips of the slot sheet). */
export function useGuestNames(enabled = true) {
  return useQuery({
    queryKey: planKeys.guestNames,
    queryFn: () => apiGet<{ items: string[] }>('/plan/guest-names'),
    select: (data) => data.items,
    enabled,
  });
}

/** The last 8 weeks with meals to copy ("Ripeti una settimana passata"). */
export function usePastWeeks(enabled = true) {
  const today = localToday();
  return useQuery({
    queryKey: planKeys.pastWeeks(today),
    queryFn: () => apiGet<{ items: PastWeek[] }>(`/plan/past-weeks?today=${today}`),
    select: (data) => data.items,
    enabled,
  });
}

// --- cache ----------------------------------------------------------------------------

/**
 * Write the slots returned by a mutation into every cached week and the upcoming meals,
 * so the change shows at once; `invalidateKitchen` then reads the derived fields again
 * (leftovers of the origin, shopping list, …).
 */
export function applySlots(queryClient: QueryClient, slots: readonly Slot[]): void {
  const byId = new Map(slots.map((slot) => [slot.id, slot]));
  const replace = (slot: Slot) => byId.get(slot.id) ?? slot;
  queryClient.setQueriesData<Week>({ queryKey: [...queryKeys.plan, 'week'] }, (week) =>
    week ? { ...week, slots: week.slots.map(replace) } : week,
  );
  queryClient.setQueriesData<{ items: Slot[] }>({ queryKey: [...queryKeys.plan, 'upcoming'] }, (data) =>
    data ? { items: data.items.map(replace) } : data,
  );
}

// --- mutations ------------------------------------------------------------------------

/**
 * Every plan mutation shares this key and one scope: they run one after the other (quick
 * taps on a stepper arrive in order) and only the last of a burst reads the kitchen again,
 * so an older answer never overwrites a newer value on screen (as `useUpdateSettings`).
 */
export const planMutationKey = [...queryKeys.plan, 'mutation'] as const;
const PLAN_SCOPE = { id: 'plan' };

async function settle(queryClient: QueryClient): Promise<void> {
  if (queryClient.isMutating({ mutationKey: planMutationKey }) > 1) return;
  await invalidateKitchen(queryClient);
}

/** The visible effect of `changes` on `slot`, before the server answers. */
export function optimisticSlot(slot: Slot, changes: SlotChanges): Slot {
  const next = { ...slot };
  if (changes.people !== undefined) {
    if (changes.servings === undefined && slot.servings === slot.people) next.servings = changes.people;
    next.people = changes.people;
  }
  if (changes.servings !== undefined) next.servings = changes.servings;
  if (changes.guest_names !== undefined) next.guest_names = changes.guest_names;
  if (changes.skipped !== undefined) next.skipped = changes.skipped;
  return next;
}

function cachedSlot(queryClient: QueryClient, id: number): Slot | undefined {
  for (const [, week] of queryClient.getQueriesData<Week>({ queryKey: [...queryKeys.plan, 'week'] })) {
    const found = week?.slots.find((slot) => slot.id === id);
    if (found) return found;
  }
  return undefined;
}

function patchSlot(id: number, changes: SlotChanges): Promise<SlotChangeResult> {
  return apiSend<SlotChangeResult>('PATCH', `/plan/slots/${id}?today=${localToday()}`, changes);
}

/** The slot sheet: recipe, kind, people, guests, servings, "saltato". */
export function usePatchSlot() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: planMutationKey,
    scope: PLAN_SCOPE,
    mutationFn: ({ id, changes }: { id: number; changes: SlotChanges }) => patchSlot(id, changes),
    onMutate: async ({ id, changes }) => {
      await queryClient.cancelQueries({ queryKey: queryKeys.plan });
      const before = cachedSlot(queryClient, id);
      if (before) applySlots(queryClient, [optimisticSlot(before, changes)]);
      return { before };
    },
    onError: (_error, _variables, context) => {
      if (context?.before) applySlots(queryClient, [context.before]);
    },
    onSuccess: (result) => applySlots(queryClient, [result.slot, ...result.flagged_leftovers]),
    onSettled: () => settle(queryClient),
  });
}

/** "Metti negli avanzi": the first suitable empty slot (`targetId` undefined) or a chosen one. */
export function usePutLeftovers() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: planMutationKey,
    scope: PLAN_SCOPE,
    mutationFn: ({ originId, targetId }: { originId: number; targetId?: number }) =>
      apiSend<LeftoversResult>(
        'POST',
        `/plan/slots/${originId}/leftovers?today=${localToday()}`,
        targetId === undefined ? {} : { target_slot_id: targetId },
      ),
    onSuccess: (result) => applySlots(queryClient, [result.slot, result.origin]),
    onSettled: () => settle(queryClient),
  });
}

/** "Ripeti una settimana passata": copy `sourceWeek` into the empty slots of `targetWeek`. */
export function useRepeatWeek() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: planMutationKey,
    scope: PLAN_SCOPE,
    mutationFn: ({ sourceWeek, targetWeek }: { sourceWeek: string; targetWeek: string }) =>
      apiSend<RepeatResult>('POST', `/plan/repeat?today=${localToday()}`, {
        source_week: sourceWeek,
        target_week: targetWeek,
      }),
    onSuccess: (result) => applySlots(queryClient, result.week.slots),
    onSettled: () => settle(queryClient),
  });
}

/**
 * Drag a planned meal onto an empty slot (desktop grid, PIANO.md §4.5): the target gets
 * the recipe, people, guests and servings, then the source goes back to empty with the
 * household's people. Linked leftovers of the source are flagged by the server, never
 * emptied. Two `PATCH`es of the existing contract (no new route): the target is filled
 * first, so a failure in between leaves the meal planned twice rather than lost.
 */
export function useMoveMeal() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: planMutationKey,
    scope: PLAN_SCOPE,
    mutationFn: async ({ source, target, household }: { source: Slot; target: Slot; household: number }) => {
      // A meal, or a Proponimi draft: dragging a draft accepts it where it is dropped.
      const recipe = source.kind === 'recipe' ? source.recipe : (source.draft?.recipe ?? null);
      if (recipe === null) throw new Error('only a meal with a recipe can be moved');
      const filled = await patchSlot(target.id, {
        recipe_id: recipe.id,
        people: source.people,
        servings: source.servings,
        guest_names: source.guest_names,
      });
      applySlots(queryClient, [filled.slot]);
      const emptied = await patchSlot(source.id, {
        kind: 'empty',
        people: household,
        servings: household,
        guest_names: [],
      });
      return { slot: filled.slot, emptied: emptied.slot, flagged_leftovers: emptied.flagged_leftovers };
    },
    onSuccess: (result) => applySlots(queryClient, [result.slot, result.emptied, ...result.flagged_leftovers]),
    onSettled: () => settle(queryClient),
  });
}

// --- Proponimi (docs/API.md, "Proponimi (T25)") -----------------------------------------

function proposalsPath(path: string, monday?: string): string {
  const params = new URLSearchParams({ today: localToday() });
  if (monday !== undefined) params.set('week', monday);
  return `/plan/proposals${path}?${params.toString()}`;
}

/** "Proponimi": a new round of drafts for the empty slots of the week from today. */
export function useProposeWeek() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: planMutationKey,
    scope: PLAN_SCOPE,
    mutationFn: (monday: string) => apiSend<ProposeResult>('POST', proposalsPath('', monday)),
    onSuccess: (result) => applySlots(queryClient, result.week.slots),
    onSettled: () => settle(queryClient),
  });
}

/** "cambia" on one draft: the next best recipe of this round, or none. */
export function useChangeDraft() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: planMutationKey,
    scope: PLAN_SCOPE,
    mutationFn: (slotId: number) => apiSend<ChangeDraftResult>('POST', proposalsPath(`/slots/${slotId}/change`)),
    onSuccess: (result) => applySlots(queryClient, [result.slot]),
    onSettled: () => settle(queryClient),
  });
}

/** "Accetta tutto": every draft of the week becomes a planned meal. */
export function useAcceptDrafts() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: planMutationKey,
    scope: PLAN_SCOPE,
    mutationFn: (monday: string) => apiSend<AcceptDraftsResult>('POST', proposalsPath('/accept', monday)),
    onSuccess: (result) => applySlots(queryClient, result.week.slots),
    onSettled: () => settle(queryClient),
  });
}

/** "Scarta le proposte": every draft of the week goes away. */
export function useDiscardDrafts() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationKey: planMutationKey,
    scope: PLAN_SCOPE,
    mutationFn: (monday: string) => apiSend<DiscardDraftsResult>('DELETE', proposalsPath('', monday)),
    onSuccess: (result) => applySlots(queryClient, result.week.slots),
    onSettled: () => settle(queryClient),
  });
}
