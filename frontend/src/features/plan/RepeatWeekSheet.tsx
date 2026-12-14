import { History } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Button, Sheet, Skeleton } from '../../components/ui';
import { usePastWeeks } from './api';
import { formatWeek } from './dates';
import type { PlanActions } from './usePlanActions';

/** Titles shown in the preview of a past week; the others are counted in `meals`. */
const PREVIEW_TITLES = 4;

/**
 * "Ripeti una settimana passata" (PIANO.md §4.5): the last 8 weeks with meals, with a
 * preview of their titles; one tap copies the meals with a recipe into the **empty**
 * slots of the shown week (same day and meal; the server skips past days).
 */
export function RepeatWeekSheet({ targetWeek, actions }: { targetWeek: string; actions: PlanActions }) {
  const { t, i18n } = useTranslation('plan');
  const [open, setOpen] = useState(false);
  const weeks = usePastWeeks(open);
  const items = weeks.data ?? [];

  return (
    <Sheet
      open={open}
      onOpenChange={setOpen}
      title={t('repeat.title')}
      description={t('repeat.description', { week: formatWeek(targetWeek, i18n.language) })}
      trigger={
        // On the phone a short label keeps "Proponimi" and this button on the title's row.
        <Button variant="secondary" aria-label={t('repeat.open')}>
          <History aria-hidden />
          <span className="sm:hidden">{t('repeat.short')}</span>
          <span className="hidden sm:inline">{t('repeat.open')}</span>
        </Button>
      }
    >
      {weeks.isPending ? (
        <div aria-busy="true" className="flex flex-col gap-2">
          <span className="sr-only">{t('common:loading')}</span>
          <Skeleton className="h-16 w-full" />
          <Skeleton className="h-16 w-full" />
        </div>
      ) : items.length === 0 ? (
        <p className="text-sm text-muted-foreground">{weeks.isError ? t('errors.generic') : t('repeat.empty')}</p>
      ) : (
        <ul aria-label={t('repeat.weeks')} className="flex flex-col gap-2">
          {items.map((week) => {
            const shown = week.titles.slice(0, PREVIEW_TITLES);
            const others = week.titles.length - shown.length;
            return (
              <li key={week.week_start}>
                <button
                  type="button"
                  disabled={actions.busy}
                  onClick={() => actions.repeat(week.week_start, targetWeek, () => setOpen(false))}
                  className="flex min-h-touch w-full flex-col gap-0.5 rounded-2xl border border-border p-3 text-left hover:bg-muted disabled:opacity-50"
                >
                  <span className="font-semibold">
                    {formatWeek(week.week_start, i18n.language)}
                    <span className="font-normal text-muted-foreground">
                      {' · '}
                      {t('repeat.meals', { count: week.meals })}
                    </span>
                  </span>
                  <span className="text-sm text-muted-foreground">
                    {shown.join(', ')}
                    {others > 0 && t('repeat.others', { count: others })}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </Sheet>
  );
}
