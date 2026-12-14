import { useTranslation } from 'react-i18next';

import { useToast } from '../../components/ui';
import {
  useAcceptDrafts,
  useChangeDraft,
  useDiscardDrafts,
  useMoveMeal,
  usePatchSlot,
  useProposeWeek,
  usePutLeftovers,
  useRepeatWeek,
} from './api';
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
  const propose = useProposeWeek();
  const changeDraft = useChangeDraft();
  const acceptDrafts = useAcceptDrafts();
  const discardDrafts = useDiscardDrafts();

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
    busy:
      leftovers.isPending ||
      repeat.isPending ||
      move.isPending ||
      propose.isPending ||
      changeDraft.isPending ||
      acceptDrafts.isPending ||
      discardDrafts.isPending,
    /** Which Proponimi action is running (its button shows a spinner). */
    proposing: propose.isPending,
    accepting: acceptDrafts.isPending,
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
    /** "Proponimi" on the week starting on `monday`: the drafts appear in the plan. */
    propose(monday: string) {
      propose.mutate(monday, {
        onSuccess: (result) => {
          if (result.outcome !== 'proposed') toast({ title: t(`proposals.outcome.${result.outcome}`) });
        },
        onError: fail,
      });
    },
    /** "cambia" on one draft; with no other recipe the slot goes back to empty. */
    changeDraft(slot: Slot) {
      changeDraft.mutate(slot.id, {
        onSuccess: (result) => {
          if (result.outcome === 'no_other_proposal') toast({ title: t('proposals.noOther') });
        },
        onError: fail,
      });
    },
    /** A tap on a draft accepts it (the slot sheet opens only on a planned meal). */
    acceptDraft(slot: Slot) {
      if (!slot.draft) return;
      patch.mutate({ id: slot.id, changes: { recipe_id: slot.draft.recipe.id } }, { onError: fail });
    },
    acceptAll(monday: string) {
      acceptDrafts.mutate(monday, { onError: fail });
    },
    discardAll(monday: string) {
      discardDrafts.mutate(monday, { onError: fail });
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
