import { AlertTriangle, Undo2, UtensilsCrossed } from 'lucide-react';
import { useState, type DragEvent } from 'react';
import { useTranslation } from 'react-i18next';

import { Button, Chip } from '../../components/ui';
import { cn } from '../../lib/cn';
import { longMealRef, shortMealRef } from './format';
import type { Slot } from './types';

/** Data type of a dragged meal (desktop grid). */
export const DRAG_TYPE = 'application/x-mestolo-slot';

export interface SlotActions {
  /** Open the slot sheet. */
  open: (slot: Slot) => void;
  /** "Metti negli avanzi" in one tap (the server's `leftovers.target`). */
  putLeftovers: (slot: Slot) => void;
  /** Long press on "Metti negli avanzi": choose the target. */
  chooseLeftoverTarget: (slot: Slot) => void;
  /** "Saltato" / "Annulla". */
  setSkipped: (slot: Slot, skipped: boolean) => void;
  /** A dragged meal dropped on this (empty) slot; `null` when dragging is off. */
  drop: ((sourceId: number, target: Slot) => void) | null;
  /** Whether a dragged meal may be dropped on this slot. */
  canDrop: (target: Slot) => boolean;
  /** Whether this meal may be dragged. */
  canDrag: (slot: Slot) => boolean;
  /** An action of the plan is running: the buttons wait. */
  busy: boolean;
}

/** What the card says about the meal (title line). */
function useSlotTitle(slot: Slot): { text: string; muted: boolean } {
  const { t } = useTranslation('plan');
  switch (slot.kind) {
    case 'recipe':
      return { text: slot.recipe?.title ?? t('kind.recipe'), muted: false };
    case 'leftover':
      return { text: t('slot.leftoverOf', { title: slot.recipe?.title ?? '' }), muted: false };
    case 'free':
      return { text: t('kind.free'), muted: true };
    case 'out':
      return { text: t('kind.out'), muted: true };
    default:
      return { text: t('kind.empty'), muted: true };
  }
}

/** "3 persone · Anna, Marco · 6 porzioni": only what differs from the defaults. */
function useSlotMeta(slot: Slot, household: number): string {
  const { t } = useTranslation('plan');
  if (slot.kind === 'free' || slot.kind === 'out') return '';
  const parts: string[] = [];
  if (slot.people !== household || slot.guest_names.length > 0) {
    parts.push(t('slot.people', { count: slot.people }));
  }
  if (slot.guest_names.length > 0) parts.push(slot.guest_names.join(', '));
  if (slot.kind === 'recipe' && slot.servings !== slot.people) {
    parts.push(t('common:servings.count', { count: slot.servings }));
  }
  return parts.join(' · ');
}

/**
 * A meal of the plan (PIANO.md §4.5). The card opens the slot sheet; under it, only the
 * one-tap actions the plan asks for: "Avanzano N porzioni → Metti negli avanzi" and
 * "Saltato" (today and the 7 days before, undoable). A leftover slot whose origin changed
 * shows a warning (the sheet has the actions): it is never emptied silently.
 */
export function SlotCard({
  slot,
  today,
  household,
  actions,
}: {
  slot: Slot;
  today: string;
  household: number;
  actions: SlotActions;
}) {
  const { t, i18n } = useTranslation('plan');
  const title = useSlotTitle(slot);
  const meta = useSlotMeta(slot, household);
  const [dropping, setDropping] = useState(false);
  const leftovers = slot.kind === 'recipe' && !slot.skipped ? slot.leftovers : null;
  const spare = leftovers?.spare_servings ?? 0;
  const draggable = actions.drop !== null && actions.canDrag(slot);
  const droppable = actions.drop !== null && actions.canDrop(slot);

  const dragHandlers = {
    draggable: draggable || undefined,
    onDragStart: draggable
      ? (event: DragEvent) => {
          event.dataTransfer.setData(DRAG_TYPE, String(slot.id));
          event.dataTransfer.effectAllowed = 'move';
        }
      : undefined,
    onDragOver: droppable
      ? (event: DragEvent) => {
          if (!event.dataTransfer.types.includes(DRAG_TYPE)) return;
          event.preventDefault();
          event.dataTransfer.dropEffect = 'move';
          setDropping(true);
        }
      : undefined,
    onDragLeave: droppable ? () => setDropping(false) : undefined,
    onDrop: droppable
      ? (event: DragEvent) => {
          event.preventDefault();
          setDropping(false);
          const sourceId = Number(event.dataTransfer.getData(DRAG_TYPE));
          if (sourceId && sourceId !== slot.id) actions.drop?.(sourceId, slot);
        }
      : undefined,
  };

  return (
    <div
      role="group"
      aria-label={longMealRef(t, i18n.language, slot)}
      data-slot={`${slot.date}:${slot.meal}`}
      data-kind={slot.kind}
      {...dragHandlers}
      className={cn(
        'flex min-w-0 flex-col rounded-2xl border bg-surface shadow-card',
        slot.kind === 'empty' ? 'border-dashed border-border' : 'border-border/70',
        slot.date < today && 'bg-muted/40',
        draggable && 'cursor-grab active:cursor-grabbing',
        dropping && 'border-primary ring-2 ring-ring',
      )}
    >
      <button
        type="button"
        aria-haspopup="dialog"
        onClick={() => actions.open(slot)}
        className="flex min-h-touch w-full min-w-0 items-start gap-2 rounded-2xl p-3 text-left hover:bg-muted/60"
      >
        <span className="min-w-0 flex-1">
          <span className="block text-xs font-medium uppercase tracking-wide text-muted-foreground">
            {t(`meal.${slot.meal}`)}
          </span>
          <span
            className={cn(
              'mt-0.5 block break-words font-semibold leading-snug',
              title.muted && 'font-normal text-muted-foreground',
              slot.skipped && 'line-through decoration-2',
            )}
          >
            {title.text}
          </span>
          {meta && <span className="mt-0.5 block break-words text-sm text-muted-foreground">{meta}</span>}
        </span>
      </button>

      {slot.leftover_issue && (
        <p className="mx-3 mb-3 flex items-start gap-1.5 rounded-xl bg-warning-soft px-2.5 py-2 text-sm text-warning">
          <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0" />
          <span>{t(`issue.${slot.leftover_issue}`)}</span>
        </p>
      )}

      {(spare > 0 || slot.can_skip || slot.skipped) && (
        <div className="mt-auto flex flex-col items-stretch gap-1.5 px-3 pb-3">
          {spare > 0 && (
            <span className="text-sm text-muted-foreground">{t('leftovers.spare', { count: spare })}</span>
          )}
          {spare > 0 && leftovers?.target && (
            <Button
              variant="secondary"
              className="h-auto min-w-0 justify-start px-3 py-1.5 text-left"
              disabled={actions.busy}
              title={t('leftovers.putHint', { meal: shortMealRef(t, i18n.language, leftovers.target) })}
              onClick={() => actions.putLeftovers(slot)}
              onContextMenu={(event) => {
                // A long press (Android) or a right click: choose the slot.
                event.preventDefault();
                actions.chooseLeftoverTarget(slot);
              }}
            >
              <UtensilsCrossed aria-hidden />
              {t('leftovers.put')}
            </Button>
          )}
          {slot.skipped ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <Chip tone="warning">{t('skip.skipped')}</Chip>
              <Button
                variant="ghost"
                className="px-2"
                disabled={actions.busy}
                aria-label={t('skip.undoFor', { meal: longMealRef(t, i18n.language, slot) })}
                onClick={() => actions.setSkipped(slot, false)}
              >
                <Undo2 aria-hidden />
                {t('skip.undo')}
              </Button>
            </div>
          ) : (
            slot.can_skip && (
              <Button
                variant="secondary"
                className="justify-start px-3"
                disabled={actions.busy}
                aria-label={t('skip.markFor', { meal: longMealRef(t, i18n.language, slot) })}
                onClick={() => actions.setSkipped(slot, true)}
              >
                {t('skip.mark')}
              </Button>
            )
          )}
        </div>
      )}
    </div>
  );
}
