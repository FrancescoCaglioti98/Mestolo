import { useTranslation } from 'react-i18next';

import { useToast } from '../../components/ui';
import { useMoveMeal, usePatchSlot, usePutLeftovers, useRepeatWeek } from './api';
import { planErrorText, shortMealRef } from './format';
import type { Slot, SlotChanges } from './types';

/**
 * The plan's actions with their messages: a toast for an error (translated from the API
 * code), for leftovers that became "da sistemare" after a change (never emptied, the
 * cards show the warning) and for what a one-tap action did.
 */
export function usePlanActions() {
  const { t, i18n } = useTranslation('plan');
  const { toast } = useToast();
  const patch = usePatchSlot();
  const leftovers = usePutLeftovers();
  const repeat = useRepeatWeek();
  const move = useMoveMeal();

  const fail = (error: unknown) => toast({ title: planErrorText(t, i18n.language, error), tone: 'danger' });
  const warnFlagged = (flagged: Slot[]) => {
    if (flagged.length === 0) return;
    toast({
      title: t('issue.flagged', { count: flagged.length }),
      description: flagged.map((slot) => shortMealRef(t, i18n.language, slot)).join(', '),
    });
  };

  return {
    /** A terminal action is running (one-tap buttons wait; steppers do not). */
    busy: leftovers.isPending || repeat.isPending || move.isPending,
    update(slot: Slot, changes: SlotChanges, onDone?: () => void) {
      patch.mutate(
        { id: slot.id, changes },
        {
          onSuccess: (result) => {
            warnFlagged(result.flagged_leftovers);
            onDone?.();
          },
          onError: fail,
        },
      );
    },
    putLeftovers(origin: Slot, targetId?: number, onDone?: () => void) {
      leftovers.mutate(
        { originId: origin.id, targetId },
        {
          onSuccess: (result) => {
            toast({
              title: t('leftovers.done', { meal: shortMealRef(t, i18n.language, result.slot) }),
              tone: 'success',
            });
            onDone?.();
          },
          onError: fail,
        },
      );
    },
    repeat(sourceWeek: string, targetWeek: string, onDone?: () => void) {
      repeat.mutate(
        { sourceWeek, targetWeek },
        {
          onSuccess: (result) => {
            toast(
              result.copied === 0
                ? { title: t('repeat.none') }
                : { title: t('repeat.done', { count: result.copied }), tone: 'success' },
            );
            onDone?.();
          },
          onError: fail,
        },
      );
    },
    move(source: Slot, target: Slot, household: number) {
      move.mutate(
        { source, target, household },
        {
          onSuccess: (result) => {
            toast({ title: t('move.done', { meal: shortMealRef(t, i18n.language, target) }), tone: 'success' });
            warnFlagged(result.flagged_leftovers);
          },
          onError: fail,
        },
      );
    },
  };
}

export type PlanActions = ReturnType<typeof usePlanActions>;
