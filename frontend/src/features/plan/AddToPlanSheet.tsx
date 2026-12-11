import { CalendarPlus } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Button, Sheet, Skeleton, useToast } from '../../components/ui';
import { cn } from '../../lib/cn';
import { usePatchSlot, useUpcoming } from './api';
import { formatLongDay } from './dates';
import { planErrorText, shortMealRef } from './format';
import type { Slot } from './types';

/** What a slot holds now, as one short line ("Libero", "Avanzi: Lasagne", the title…). */
function useSlotContent() {
  const { t } = useTranslation('plan');
  return (slot: Slot): string => {
    if (slot.kind === 'recipe') return slot.recipe?.title ?? t('kind.recipe');
    if (slot.kind === 'leftover') return t('slot.leftoverOf', { title: slot.recipe?.title ?? '' });
    return t(`kind.${slot.kind}`);
  };
}

/**
 * "Aggiungi al piano" of the recipe page (PIANO.md §4.5): a sheet with the next 14
 * meals, each with what it holds now; one tap puts the recipe there (`PATCH` with
 * `recipe_id`) and closes the sheet.
 */
export function AddToPlanSheet({ recipeId }: { recipeId: number }) {
  const { t, i18n } = useTranslation('plan');
  const { toast } = useToast();
  const [open, setOpen] = useState(false);
  const upcoming = useUpcoming(open);
  const patch = usePatchSlot();
  const content = useSlotContent();
  const slots = upcoming.data ?? [];
  const days = [...new Set(slots.map((slot) => slot.date))];

  const choose = (slot: Slot) =>
    patch.mutate(
      { id: slot.id, changes: { recipe_id: recipeId } },
      {
        onSuccess: (result) => {
          toast({ title: t('add.done', { meal: shortMealRef(t, i18n.language, result.slot) }), tone: 'success' });
          if (result.flagged_leftovers.length > 0) {
            toast({ title: t('issue.flagged', { count: result.flagged_leftovers.length }) });
          }
          setOpen(false);
        },
        onError: (error) => toast({ title: planErrorText(t, i18n.language, error), tone: 'danger' }),
      },
    );

  return (
    <Sheet
      open={open}
      onOpenChange={setOpen}
      title={t('add.title')}
      description={t('add.description')}
      trigger={
        <Button>
          <CalendarPlus aria-hidden />
          {t('add.open')}
        </Button>
      }
    >
      {upcoming.isPending ? (
        <div aria-busy="true" className="flex flex-col gap-2">
          <span className="sr-only">{t('common:loading')}</span>
          <Skeleton className="h-11 w-full" />
          <Skeleton className="h-11 w-full" />
          <Skeleton className="h-11 w-full" />
        </div>
      ) : upcoming.isError ? (
        <p className="text-sm text-muted-foreground">{t('errors.generic')}</p>
      ) : (
        <div className="flex flex-col gap-3">
          {days.map((day) => (
            <section key={day} aria-label={formatLongDay(day, i18n.language)}>
              <h3 className="mb-1 text-sm font-semibold first-letter:uppercase">{formatLongDay(day, i18n.language)}</h3>
              <ul className="flex flex-col gap-1">
                {slots
                  .filter((slot) => slot.date === day)
                  .map((slot) => (
                    <li key={slot.id}>
                      <button
                        type="button"
                        disabled={patch.isPending}
                        onClick={() => choose(slot)}
                        className="flex min-h-touch w-full items-center gap-3 rounded-xl border border-border px-3 py-2 text-left hover:bg-muted disabled:opacity-50"
                      >
                        <span className="w-16 shrink-0 text-sm font-medium">{t(`meal.${slot.meal}`)}</span>
                        <span
                          className={cn(
                            'min-w-0 flex-1 truncate text-sm',
                            slot.kind === 'recipe' || slot.kind === 'leftover' ? 'font-medium' : 'text-muted-foreground',
                          )}
                        >
                          {content(slot)}
                        </span>
                      </button>
                    </li>
                  ))}
              </ul>
            </section>
          ))}
        </div>
      )}
    </Sheet>
  );
}
