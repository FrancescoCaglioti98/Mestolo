import { ArrowLeft, ArrowRight, Check, List, ListOrdered, Rows3, Timer, X } from 'lucide-react';
import { useCallback, useEffect, useRef, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';

import { Button, Chip, EmptyState, ServingsStepper, Sheet, Skeleton, useToast } from '../../components/ui';
import { ApiError } from '../../lib/api';
import { cn } from '../../lib/cn';
import { highlightSegments, stepMentions, stepTimers } from '../../lib/recipeText';
import { useRecipe } from '../recipes/api';
import { groupBySection, shownLine } from '../recipes/format';
import type { Recipe, RecipeLine, RecipeStep } from '../recipes/types';
import { useFinishCooking, usePlanMeal } from './api';
import { formatClock, remainingSeconds, type CookingTimer } from './timers';
import { useCookingTimers } from './useCookingTimers';
import { useWakeLock } from './useWakeLock';

/** Horizontal distance (px) of a swipe that changes step. */
const SWIPE_PX = 60;

function positiveInt(value: string | null): number | null {
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null;
}

interface StepInfo {
  step: RecipeStep;
  /** 1-based position in the whole recipe. */
  number: number;
  section: string;
  /** 1-based position in its section, and the size of the section. */
  inSection: number;
  sectionSize: number;
}

function stepInfos(steps: readonly RecipeStep[]): StepInfo[] {
  const infos: StepInfo[] = [];
  for (const section of groupBySection(steps)) {
    section.items.forEach((step, index) =>
      infos.push({
        step,
        number: infos.length + 1,
        section: section.group,
        inSection: index + 1,
        sectionSize: section.items.length,
      }),
    );
  }
  return infos;
}

/** The names a step may use for a line: catalog names and the line's own text. */
function lineNames(line: RecipeLine): string[] {
  const names = [line.split?.label ?? line.raw_text.replace(/[\d.,/½¼¾]+/g, ' ')];
  if (line.ingredient) names.push(line.ingredient.name_it, line.ingredient.name_en);
  return names;
}

function StepText({ text }: { text: string }) {
  return (
    <>
      {highlightSegments(text).map((segment, index) =>
        segment.kind === 'text' ? (
          <span key={index}>{segment.text}</span>
        ) : (
          <strong
            key={index}
            data-highlight={segment.kind}
            className="whitespace-nowrap rounded-md bg-accent px-1 font-semibold text-accent-foreground"
          >
            {segment.text}
          </strong>
        ),
      )}
    </>
  );
}

function LineText({ line }: { line: RecipeLine }) {
  const { t, i18n } = useTranslation('recipes');
  const shown = shownLine(t, line, i18n.language);
  const amount = shown.amount && <strong className="font-semibold">{shown.amount}</strong>;
  return (
    <span>
      {shown.amountFirst ? amount : null}
      {shown.amount && shown.amountFirst ? ' ' : null}
      {shown.text}
      {shown.amount && !shown.amountFirst ? ' ' : null}
      {shown.amountFirst ? null : amount}
    </span>
  );
}

function IngredientsSheet({ recipe }: { recipe: Recipe }) {
  const { t } = useTranslation('cooking');
  return (
    <Sheet
      title={t('ingredients.title')}
      description={t('common:servings.count', { count: recipe.shown_servings })}
      trigger={
        <Button variant="secondary">
          <List aria-hidden />
          {t('ingredients.open')}
        </Button>
      }
    >
      {recipe.ingredients.length === 0 ? (
        <p className="text-muted-foreground">{t('ingredients.none')}</p>
      ) : (
        <div className="flex flex-col gap-4">
          {groupBySection(recipe.ingredients).map((section, index) => (
            <div key={`${index}-${section.group}`}>
              {section.group && <h3 className="mb-1 font-semibold">{section.group}</h3>}
              <ul>
                {section.items.map((line) => (
                  <li key={line.id} className="border-b border-border/60 py-2 text-lg last:border-0">
                    <LineText line={line} />
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}
    </Sheet>
  );
}

function TimersBar({
  timers,
  now,
  onRemove,
}: {
  timers: CookingTimer[];
  now: number;
  onRemove: (id: string) => void;
}) {
  const { t } = useTranslation('cooking');
  if (timers.length === 0) return null;
  return (
    <section aria-label={t('timers.label')} className="border-b border-border bg-surface px-4 py-2">
      <ul className="mx-auto flex max-w-3xl flex-wrap gap-2">
        {timers.map((timer) => {
          const left = remainingSeconds(timer, now);
          const done = left === 0;
          const label = t('timers.item', { step: timer.step, duration: timer.text });
          return (
            <li
              key={timer.id}
              data-timer={timer.id}
              aria-label={label}
              className={cn(
                'flex items-center gap-2 rounded-2xl border py-1 pl-3',
                done ? 'border-primary bg-accent text-accent-foreground' : 'border-border bg-background',
              )}
            >
              <Timer aria-hidden className="size-4 shrink-0" />
              <span className="flex flex-col leading-tight">
                <span className="text-xs text-muted-foreground">{label}</span>
                <span role="timer" aria-live={done ? 'assertive' : 'off'} className="text-lg font-semibold tabular-nums">
                  {done ? t('timers.done') : formatClock(left)}
                </span>
              </span>
              <Button
                variant="ghost"
                size="icon"
                aria-label={t('timers.remove', { step: timer.step })}
                onClick={() => onRemove(timer.id)}
              >
                <X aria-hidden />
              </Button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function StepView({
  info,
  total,
  recipe,
  onTimer,
}: {
  info: StepInfo;
  total: number;
  recipe: Recipe;
  onTimer: (timer: { step: number; text: string; seconds: number }) => void;
}) {
  const { t } = useTranslation('cooking');
  const lines = recipe.ingredients.filter((line) => stepMentions(info.step.text, lineNames(line)));
  const timers = stepTimers(info.step.text);
  return (
    <article aria-labelledby="cooking-step-progress" className="flex flex-col gap-5">
      <div className="flex flex-col gap-1">
        {info.section && (
          <p className="text-sm font-semibold text-primary">
            {t('section', { section: info.section, current: info.inSection, count: info.sectionSize })}
          </p>
        )}
        <p id="cooking-step-progress" className="text-sm text-muted-foreground">
          {t('progress', { current: info.number, total })}
        </p>
      </div>
      <p data-testid="cooking-step-text" className="text-2xl leading-relaxed md:text-3xl">
        <StepText text={info.step.text} />
      </p>
      {timers.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {timers.map((timer) => (
            <Button
              key={timer.seconds}
              variant="secondary"
              aria-label={t('timers.startLabel', { duration: timer.text })}
              onClick={() => onTimer({ step: info.number, ...timer })}
            >
              <Timer aria-hidden />
              {t('timers.start', { duration: timer.text })}
            </Button>
          ))}
        </div>
      )}
      {lines.length > 0 && (
        <section aria-labelledby="cooking-step-ingredients" className="rounded-2xl bg-muted/60 p-4">
          <h2 id="cooking-step-ingredients" className="mb-1 text-sm font-semibold text-muted-foreground">
            {t('ingredients.inStep')}
          </h2>
          <ul>
            {lines.map((line) => (
              <li key={line.id} className="py-1 text-lg">
                <LineText line={line} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </article>
  );
}

function StepsList({ infos, current, onPick }: { infos: StepInfo[]; current: number; onPick: (index: number) => void }) {
  const { t } = useTranslation('cooking');
  return (
    <section aria-label={t('steps')} className="flex flex-col gap-4">
      {groupBySection(infos.map((info) => ({ ...info, group: info.section }))).map((section, index) => (
        <div key={`${index}-${section.group}`} className="flex flex-col gap-2">
          {section.group && <h2 className="text-lg font-semibold">{section.group}</h2>}
          <ol className="flex flex-col gap-2">
            {section.items.map((info) => (
              <li key={info.step.id}>
                <button
                  type="button"
                  aria-label={t('goToStep', { number: info.number })}
                  aria-current={info.number - 1 === current ? 'step' : undefined}
                  onClick={() => onPick(info.number - 1)}
                  className={cn(
                    'flex w-full gap-3 rounded-2xl border p-3 text-left',
                    info.number - 1 === current ? 'border-primary bg-accent/50' : 'border-border',
                  )}
                >
                  <span
                    aria-hidden
                    className="flex size-7 shrink-0 items-center justify-center rounded-full bg-muted text-sm font-semibold"
                  >
                    {info.inSection}
                  </span>
                  <span className="min-w-0 flex-1 leading-relaxed">
                    <StepText text={info.step.text} />
                  </span>
                </button>
              </li>
            ))}
          </ol>
        </div>
      ))}
    </section>
  );
}

function Frame({ header, children, footer }: { header: ReactNode; children: ReactNode; footer?: ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col bg-background">
      {header}
      <main id="main" className="mx-auto w-full max-w-3xl flex-1 px-4 pb-6 pt-5">
        {children}
      </main>
      {footer}
    </div>
  );
}

/**
 * `/cook/:id`: the cooking mode (PIANO.md §4.10). Full screen, one step at a time in big
 * text (or all the steps by section), swipe or arrow keys, the servings selector with the
 * ingredients scaled (from the plan meal when the cooking belongs to one), timers from
 * the durations in the text, the screen kept on. Nothing is saved before "Fine"; then
 * the final card (`/cook/:id/done`).
 *
 * URL: `?servings=N` (from the recipe page or a meal), `?slot=ID` (entering from a meal),
 * `?step=N` and `?view=list`: kept in the URL, so a reload stays where it was.
 */
export function CookingPage() {
  const { t } = useTranslation(['cooking', 'recipes']);
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const { toast } = useToast();
  const [params, setParams] = useSearchParams();
  const urlServings = positiveInt(params.get('servings'));
  const urlSlot = positiveInt(params.get('slot'));
  const listView = params.get('view') === 'list';
  const planMeal = usePlanMeal(id);
  const meal = planMeal.data ?? null;
  const slotId = urlSlot ?? meal?.id ?? null;
  const planServings = meal !== null && meal.id === slotId ? meal.servings : null;
  const planReady = !planMeal.isPending;
  const recipe = useRecipe(id, planReady ? (urlServings ?? planServings) : urlServings);
  const timers = useCookingTimers(id);
  const finish = useFinishCooking();
  const touchStart = useRef<number | null>(null);
  useWakeLock();

  const setParam = useCallback(
    (changes: Record<string, string | null>) =>
      setParams(
        (current) => {
          const next = new URLSearchParams(current);
          for (const [key, value] of Object.entries(changes)) {
            if (value === null) next.delete(key);
            else next.set(key, value);
          }
          return next;
        },
        { replace: true },
      ),
    [setParams],
  );

  const data = recipe.data;
  const infos = data ? stepInfos(data.steps) : [];
  const last = Math.max(0, infos.length - 1);
  const current = Math.min(last, Math.max(0, (positiveInt(params.get('step')) ?? 1) - 1));
  const goTo = useCallback(
    (index: number) => {
      setParam({ step: String(Math.min(last, Math.max(0, index)) + 1) });
    },
    [last, setParam],
  );

  useEffect(() => {
    if (listView) return undefined;
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target?.closest('input, textarea, [role="dialog"]')) return;
      if (event.key === 'ArrowRight') goTo(current + 1);
      if (event.key === 'ArrowLeft') goTo(current - 1);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [current, goTo, listView]);

  if (recipe.isError && !data) {
    const missing = recipe.error instanceof ApiError && recipe.error.status === 404;
    return (
      <Frame header={null}>
        <EmptyState
          titleAs="h1"
          title={missing ? t('recipes:detail.notFound') : t('recipes:detail.loadError')}
          actions={
            <Button asChild variant="secondary">
              <Link to="/recipes">{t('recipes:detail.back')}</Link>
            </Button>
          }
        />
      </Frame>
    );
  }
  if (!data || !planReady) {
    return (
      <Frame header={null}>
        <div aria-busy="true" className="flex flex-col gap-4">
          <span className="sr-only">{t('common:loading')}</span>
          <Skeleton className="h-8 w-3/4" />
          <Skeleton className="h-32 w-full" />
        </div>
      </Frame>
    );
  }

  const servings = data.shown_servings;
  const info = infos[current];
  const isLast = current >= last;

  const done = () =>
    finish.mutate(
      { recipe_id: id, servings, slot_id: slotId },
      {
        onSuccess: (card) => {
          timers.clear();
          const ref = card.session_id != null ? `session=${card.session_id}` : `slot=${card.slot_id}`;
          navigate(`/cook/${id}/done?${ref}`, { replace: true });
        },
        onError: (error) => {
          const code =
            error instanceof ApiError && typeof error.body === 'object' && error.body !== null
              ? (error.body as { detail?: { code?: unknown } }).detail?.code
              : undefined;
          toast({
            title: t(code === 'cooking_slot_changed' ? 'errors.slotChanged' : 'errors.finish'),
            tone: 'danger',
          });
        },
      },
    );

  const header = (
    <header className="sticky top-0 z-30 border-b border-border bg-background/95 pt-[env(safe-area-inset-top)] backdrop-blur">
      <div className="mx-auto flex max-w-3xl flex-col gap-2 px-4 py-2">
        <div className="flex items-center gap-2">
          <Button asChild variant="ghost" size="icon" className="-ml-2">
            <Link to={`/recipes/${id}`} aria-label={t('exit')}>
              <X aria-hidden />
            </Link>
          </Button>
          <h1 className="min-w-0 flex-1 truncate text-lg font-semibold">{data.title}</h1>
          {meal !== null && meal.id === slotId && <Chip tone="accent">{t(`planMeal.${meal.meal}`)}</Chip>}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ServingsStepper value={servings} onChange={(value) => setParam({ servings: String(value) })} />
          <IngredientsSheet recipe={data} />
          {infos.length > 1 && (
            <Button
              variant="ghost"
              aria-pressed={listView}
              aria-label={listView ? t('view.step') : t('view.list')}
              onClick={() => setParam({ view: listView ? null : 'list' })}
            >
              {listView ? <Rows3 aria-hidden /> : <ListOrdered aria-hidden />}
              {listView ? t('view.step') : t('view.list')}
            </Button>
          )}
        </div>
      </div>
    </header>
  );

  const footer = (
    <footer className="sticky bottom-0 z-30 border-t border-border bg-background/95 pb-[env(safe-area-inset-bottom)] backdrop-blur">
      <div className="mx-auto flex max-w-3xl gap-2 px-4 py-3">
        {!listView && infos.length > 1 && (
          <Button variant="secondary" className="flex-1" disabled={current === 0} onClick={() => goTo(current - 1)}>
            <ArrowLeft aria-hidden />
            {t('prev')}
          </Button>
        )}
        {!listView && !isLast ? (
          <Button className="flex-1" onClick={() => goTo(current + 1)}>
            {t('next')}
            <ArrowRight aria-hidden />
          </Button>
        ) : (
          <Button className="flex-1" loading={finish.isPending} onClick={done}>
            <Check aria-hidden />
            {t('finish')}
          </Button>
        )}
      </div>
    </footer>
  );

  return (
    <div aria-label={t('page', { title: data.title })} role="region">
      <Frame header={<>{header}<TimersBar timers={timers.timers} now={timers.now} onRemove={timers.remove} /></>} footer={footer}>
        {data.shown_servings !== data.servings && (
          <p role="note" className="mb-4 rounded-xl bg-info-soft px-3 py-2 text-sm text-info">
            {t('recipes:detail.stepsServingsNote', { count: data.servings })}
          </p>
        )}
        {infos.length === 0 && <p className="text-lg text-muted-foreground">{t('noSteps')}</p>}
        {info && listView && (
          <StepsList
            infos={infos}
            current={current}
            onPick={(index) => {
              setParam({ view: null, step: String(index + 1) });
            }}
          />
        )}
        {info && !listView && (
          <div
            onTouchStart={(event) => {
              touchStart.current = event.touches[0]?.clientX ?? null;
            }}
            onTouchEnd={(event) => {
              const start = touchStart.current;
              const end = event.changedTouches[0]?.clientX;
              touchStart.current = null;
              if (start === null || end === undefined) return;
              if (end - start <= -SWIPE_PX) goTo(current + 1);
              if (end - start >= SWIPE_PX) goTo(current - 1);
            }}
          >
            <StepView info={info} total={infos.length} recipe={data} onTimer={timers.start} />
          </div>
        )}
      </Frame>
    </div>
  );
}
