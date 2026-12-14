import { ChevronLeft, ChevronRight, UtensilsCrossed } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useSearchParams } from 'react-router-dom';

import { Button, Chip, EmptyState, PageHeader, Sheet, Skeleton } from '../../components/ui';
import { cn } from '../../lib/cn';
import { localToday } from '../../lib/today';
import { useSettings } from '../settings/api';
import { WishesRow } from '../wishes/WishesRow';
import { usePlanWeek } from './api';
import { addDays, formatLongDay, formatWeek, isMondayDay, mondayOf, weekDays } from './dates';
import { shortMealRef } from './format';
import { leftoverTargets } from './leftovers';
import { ProposeActions } from './ProposeActions';
import { hasDrafts } from './proposals';
import { RepeatWeekSheet } from './RepeatWeekSheet';
import { SlotCard, type SlotActions } from './SlotCard';
import { SlotSheet } from './SlotSheet';
import type { Slot } from './types';
import { usePlanActions } from './usePlanActions';

/** The grid of the computer (7 days × lunch and dinner) and dragging start at this width. */
const DESKTOP_QUERY = '(min-width: 1280px) and (pointer: fine)';

function useMediaQuery(query: string): boolean {
  const supported = typeof window !== 'undefined' && typeof window.matchMedia === 'function';
  const [matches, setMatches] = useState(() => supported && window.matchMedia(query).matches);
  useEffect(() => {
    if (!supported) return;
    const list = window.matchMedia(query);
    const onChange = () => setMatches(list.matches);
    onChange();
    list.addEventListener('change', onChange);
    return () => list.removeEventListener('change', onChange);
  }, [query, supported]);
  return matches;
}

/** The URL of the plan at `monday` (`/plan` for the current week). */
function weekPath(monday: string, thisWeek: string): string {
  return monday === thisWeek ? '/plan' : `/plan?week=${monday}`;
}

/** "‹ 14–20 dicembre ›" and, away from the current week, "Questa settimana". */
function WeekNav({ monday, thisWeek, updating }: { monday: string; thisWeek: string; updating: boolean }) {
  const { t, i18n } = useTranslation('plan');
  return (
    <div className="mb-4 flex flex-wrap items-center gap-2">
      <Button asChild variant="ghost" size="icon">
        <Link to={weekPath(addDays(monday, -7), thisWeek)} aria-label={t('week.previous')}>
          <ChevronLeft aria-hidden />
        </Link>
      </Button>
      <h2 className="min-w-0 text-center text-lg font-semibold">{formatWeek(monday, i18n.language)}</h2>
      <Button asChild variant="ghost" size="icon">
        <Link to={weekPath(addDays(monday, 7), thisWeek)} aria-label={t('week.next')}>
          <ChevronRight aria-hidden />
        </Link>
      </Button>
      {monday !== thisWeek && (
        <Button asChild variant="ghost" className="px-3">
          <Link to="/plan">{t('week.current')}</Link>
        </Button>
      )}
      <p aria-live="polite" className="ml-auto text-sm text-muted-foreground">
        {updating ? t('week.updating') : ''}
      </p>
    </div>
  );
}

/** Long press on "Metti negli avanzi": the empty slots of the week that can take them. */
function LeftoverTargetSheet({
  origin,
  slots,
  today,
  actions,
  onClose,
}: {
  origin: Slot | null;
  slots: readonly Slot[];
  today: string;
  actions: ReturnType<typeof usePlanActions>;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation('plan');
  const targets = origin ? leftoverTargets(origin, slots, today) : [];
  return (
    <Sheet
      open={origin !== null}
      onOpenChange={(open) => !open && onClose()}
      title={t('leftovers.chooseTitle')}
      description={origin ? t('leftovers.spare', { count: origin.leftovers?.spare_servings ?? 0 }) : undefined}
    >
      {targets.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t('leftovers.noTarget')}</p>
      ) : (
        <ul className="flex flex-col gap-1">
          {targets.map((target) => (
            <li key={target.id}>
              <Button
                variant="secondary"
                className="w-full justify-start"
                disabled={actions.busy}
                onClick={() => origin && actions.putLeftovers(origin, target.id, onClose)}
              >
                <UtensilsCrossed aria-hidden />
                {shortMealRef(t, i18n.language, target)}
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Sheet>
  );
}

function WeekSkeleton() {
  const { t } = useTranslation('common');
  return (
    <div aria-busy="true" className="flex flex-col gap-3">
      <span className="sr-only">{t('loading')}</span>
      {[0, 1, 2].map((index) => (
        <Skeleton key={index} className="h-36 w-full rounded-2xl" />
      ))}
    </div>
  );
}

/**
 * The days of the week, always with their 14 slots (PIANO.md §4.5). Phone: a vertical
 * list Monday → Sunday with the lunch and dinner cards; computer (≥ 1280 px): a 7 × 2
 * grid (subgrid rows keep lunches and dinners aligned) where a meal can be dragged onto
 * an empty slot. Today is highlighted.
 */
function WeekView({
  monday,
  slots,
  today,
  household,
  actions,
}: {
  monday: string;
  slots: readonly Slot[];
  today: string;
  household: number;
  actions: SlotActions;
}) {
  const { t, i18n } = useTranslation('plan');
  return (
    <ol aria-label={t('week.days')} className="flex flex-col gap-5 xl:grid xl:grid-cols-7 xl:grid-rows-[auto_auto_auto] xl:gap-x-2 xl:gap-y-2">
      {weekDays(monday).map((day) => {
        const isToday = day === today;
        const daySlots = slots.filter((slot) => slot.date === day);
        return (
          <li
            key={day}
            aria-current={isToday ? 'date' : undefined}
            className={cn(
              'flex flex-col gap-2 xl:row-span-3 xl:grid xl:grid-rows-subgrid xl:gap-2',
              isToday && '-mx-2 rounded-3xl bg-accent/60 p-2 xl:mx-0',
            )}
          >
            <h3 className={cn('flex items-center gap-2 text-sm font-semibold', day < today && 'text-muted-foreground')}>
              <span className="inline-block first-letter:uppercase">{formatLongDay(day, i18n.language)}</span>
              {isToday && <Chip tone="accent">{t('week.today')}</Chip>}
            </h3>
            <div className="grid grid-cols-2 gap-2 xl:contents">
              {daySlots.map((slot) => (
                <SlotCard key={slot.id} slot={slot} today={today} household={household} actions={actions} />
              ))}
            </div>
          </li>
        );
      })}
    </ol>
  );
}

/**
 * `/plan` (`?week=YYYY-MM-DD` for another week): the weekly plan (PIANO.md §4.5).
 *
 * - "Proponimi" (T25): first in the `PageHeader` actions, with "Accetta tutto" and "Scarta le
 *   proposte" next to it when the week has drafts; `SlotCard` draws the drafts (`slot.draft`).
 * - T23 "Voglie della settimana": the collapsible `WishesRow` right under `WeekNav` (not on
 *   past weeks: wishes only steer the proposals of the days to come).
 */
export function PlanPage() {
  const { t } = useTranslation('plan');
  const [params] = useSearchParams();
  const today = localToday();
  const thisWeek = mondayOf(today);
  const requested = params.get('week');
  const monday = requested && isMondayDay(requested) ? requested : thisWeek;
  const week = usePlanWeek(monday);
  const settings = useSettings();
  const household = settings.data?.household_size ?? 1;
  const actions = usePlanActions();
  const desktop = useMediaQuery(DESKTOP_QUERY);
  const [openId, setOpenId] = useState<number | null>(null);
  const [chooseFrom, setChooseFrom] = useState<number | null>(null);

  const slots = week.data?.week_start === monday ? week.data.slots : [];
  const find = (id: number | null) => (id === null ? null : (slots.find((slot) => slot.id === id) ?? null));
  const isFuture = (slot: Slot) => slot.date >= today;

  const slotActions: SlotActions = {
    open: (slot) => setOpenId(slot.id),
    putLeftovers: (slot) => actions.putLeftovers(slot),
    chooseLeftoverTarget: (slot) => setChooseFrom(slot.id),
    setSkipped: (slot, skipped) => actions.update(slot, { skipped }),
    acceptDraft: (slot) => actions.acceptDraft(slot),
    changeDraft: (slot) => actions.changeDraft(slot),
    drop: desktop
      ? (sourceId, target) => {
          const source = find(sourceId);
          if (source) actions.move(source, target, household);
        }
      : null,
    canDrag: (slot) =>
      isFuture(slot) &&
      ((slot.kind === 'recipe' && slot.recipe !== null && !slot.recipe.deleted) || Boolean(slot.draft)),
    canDrop: (slot) => slot.kind === 'empty' && isFuture(slot),
    busy: actions.busy,
  };

  const pastWeek = addDays(monday, 6) < today;
  return (
    <>
      <PageHeader
        title={t('common:nav.plan')}
        actions={
          !pastWeek && (
            <>
              <ProposeActions monday={monday} drafts={hasDrafts(slots)} actions={actions} />
              <RepeatWeekSheet targetWeek={monday} actions={actions} />
            </>
          )
        }
      />
      <WeekNav monday={monday} thisWeek={thisWeek} updating={week.isFetching && !week.isPending} />
      {!pastWeek && <WishesRow monday={monday} />}
      {week.isError && slots.length === 0 ? (
        <EmptyState
          title={t('week.loadError')}
          actions={<Button onClick={() => void week.refetch()}>{t('week.retry')}</Button>}
        />
      ) : slots.length === 0 ? (
        <WeekSkeleton />
      ) : (
        <WeekView monday={monday} slots={slots} today={today} household={household} actions={slotActions} />
      )}
      <SlotSheet slot={find(openId)} weekSlots={slots} today={today} actions={actions} onClose={() => setOpenId(null)} />
      <LeftoverTargetSheet
        origin={find(chooseFrom)}
        slots={slots}
        today={today}
        actions={actions}
        onClose={() => setChooseFrom(null)}
      />
    </>
  );
}
