import {
  ArrowLeft,
  ChefHat,
  ChevronDown,
  CookingPot,
  Clock,
  Gauge,
  Heart,
  MoreHorizontal,
  Pencil,
  Sparkles,
  Star,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  Users,
} from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useParams } from 'react-router-dom';

import {
  Button,
  Chip,
  Dialog,
  DialogClose,
  EmptyState,
  ServingsStepper,
  Sheet,
  Skeleton,
  useToast,
} from '../../components/ui';
import { ApiError } from '../../lib/api';
import { cn } from '../../lib/cn';
import { highlightSegments } from '../../lib/recipeText';
import { AddToPlanSheet } from '../plan/AddToPlanSheet';
import { useDeleteRecipe, usePatchRecipe, useRecipe } from './api';
import { formatDay, formatMinutes, groupBySection, shownLine } from './format';
import type { Recipe, RecipeLine, RecipeStep } from './types';

/** Link back to the list (client-side navigation keeps the cached list and its filters). */
export function BackToRecipes() {
  const { t } = useTranslation('recipes');
  return (
    <Button asChild variant="ghost" className="-ml-3 mb-2 self-start">
      <Link to="/recipes">
        <ArrowLeft aria-hidden />
        {t('detail.back')}
      </Link>
    </Button>
  );
}

function DeleteRecipe({ recipe }: { recipe: Recipe }) {
  const { t } = useTranslation('recipes');
  const navigate = useNavigate();
  const { toast } = useToast();
  const remove = useDeleteRecipe(recipe.id);
  return (
    <Dialog
      title={t('delete.title', { title: recipe.title })}
      description={
        recipe.future_meals > 0
          ? t('delete.futureMeals', { count: recipe.future_meals })
          : t('delete.noFutureMeals')
      }
      trigger={
        <Button variant="ghost" className="w-full justify-start text-danger">
          <Trash2 aria-hidden />
          {t('detail.delete')}
        </Button>
      }
      footer={
        <>
          <DialogClose asChild>
            <Button variant="secondary">{t('common:actions.cancel')}</Button>
          </DialogClose>
          <Button
            variant="danger"
            loading={remove.isPending}
            onClick={() =>
              remove.mutate(undefined, {
                onSuccess: () => {
                  toast({ title: t('delete.done'), tone: 'success' });
                  navigate('/recipes', { replace: true });
                },
                onError: () => toast({ title: t('delete.error'), tone: 'danger' }),
              })
            }
          >
            {t('delete.confirm')}
          </Button>
        </>
      }
    />
  );
}

/**
 * The quick actions at the top of the recipe page, always in view at 390×844
 * (PIANO.md §4.1). Only the actions that have a flow today are shown.
 *
 * - "Aggiungi al piano" (T21) is the **first, primary** button: it opens the sheet with
 *   the next 14 meals; "Cucina ora" (T52) right after it opens the cooking mode with the
 *   servings chosen on the page (`servings`, `null` = the recipe's own: then the cooking
 *   mode uses the servings of today's plan meal, if the recipe is in today's plan).
 * - The row wraps on narrow screens: keep at most two labelled buttons plus the icons.
 */
function QuickActions({ recipe, servings }: { recipe: Recipe; servings: number | null }) {
  const { t } = useTranslation('recipes');
  const { toast } = useToast();
  const patch = usePatchRecipe(recipe.id);
  const [moreOpen, setMoreOpen] = useState(false);
  const change = (changes: { is_favorite?: boolean; to_try?: boolean }) =>
    patch.mutate(changes, { onError: () => toast({ title: t('detail.flagError'), tone: 'danger' }) });

  return (
    <div role="group" aria-label={t('detail.actions')} data-testid="recipe-actions" className="flex flex-wrap items-center gap-2">
      <AddToPlanSheet recipeId={recipe.id} />
      <Button asChild variant="secondary">
        <Link to={servings === null ? `/cook/${recipe.id}` : `/cook/${recipe.id}?servings=${servings}`}>
          <CookingPot aria-hidden />
          {t('detail.cookNow')}
        </Link>
      </Button>
      <Button
        variant="secondary"
        aria-pressed={recipe.is_favorite}
        className={cn(recipe.is_favorite && 'border-primary bg-accent text-accent-foreground')}
        onClick={() => change({ is_favorite: !recipe.is_favorite })}
      >
        <Heart aria-hidden className={cn(recipe.is_favorite && 'fill-current text-primary')} />
        {t('detail.favorite')}
      </Button>
      <Button asChild variant="secondary">
        <Link to={`/recipes/${recipe.id}/edit`}>
          <Pencil aria-hidden />
          {t('detail.edit')}
        </Link>
      </Button>
      <Sheet
        open={moreOpen}
        onOpenChange={setMoreOpen}
        title={t('detail.more')}
        trigger={
          <Button variant="ghost" size="icon" aria-label={t('detail.more')}>
            <MoreHorizontal aria-hidden />
          </Button>
        }
      >
        <div className="flex flex-col gap-1">
          <Button
            variant="ghost"
            className="w-full justify-start"
            onClick={() => {
              change({ to_try: !recipe.to_try });
              setMoreOpen(false);
            }}
          >
            <Sparkles aria-hidden />
            {recipe.to_try ? t('detail.unmarkToTry') : t('detail.markToTry')}
          </Button>
          <p className="px-4 pb-2 text-sm text-muted-foreground">{t('detail.toTryHint')}</p>
          <DeleteRecipe recipe={recipe} />
        </div>
      </Sheet>
    </div>
  );
}

function Header({ recipe, servings }: { recipe: Recipe; servings: number | null }) {
  const { t } = useTranslation('recipes');
  const facts: { icon: typeof Clock; text: string; label?: string }[] = [];
  if (recipe.total_min !== null) {
    facts.push({
      icon: Clock,
      text: formatMinutes(t, recipe.total_min),
      label:
        recipe.prep_min !== null && recipe.cook_min !== null
          ? t('time.split', { prep: formatMinutes(t, recipe.prep_min), cook: formatMinutes(t, recipe.cook_min) })
          : t('time.total'),
    });
  }
  facts.push({ icon: Users, text: t('common:servings.count', { count: recipe.servings }) });
  if (recipe.difficulty) facts.push({ icon: Gauge, text: t(`difficulty.${recipe.difficulty}`) });

  return (
    <section className="mb-8 flex flex-col gap-4 md:flex-row md:items-start md:gap-8">
      {recipe.photo_url && (
        <img
          src={recipe.photo_url}
          alt={t('detail.photoAlt', { title: recipe.title })}
          className="aspect-video max-h-56 w-full rounded-2xl bg-muted object-cover md:max-h-none md:w-2/5"
        />
      )}
      <div className="flex min-w-0 flex-1 flex-col gap-3">
        <div className="flex flex-wrap gap-1.5">
          <Chip tone="accent">{t(`categories.${recipe.category}`)}</Chip>
          {recipe.to_try && <Chip tone="info" icon={<Sparkles aria-hidden />}>{t('badges.to_try')}</Chip>}
          {recipe.tags.map((tag) => (
            <Chip key={tag}>{tag}</Chip>
          ))}
        </div>
        <h1 className="text-2xl font-bold leading-tight tracking-tight md:text-3xl">{recipe.title}</h1>
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-muted-foreground">
          {facts.map(({ icon: Icon, text, label }) => (
            <li key={text} className="inline-flex items-center gap-1.5" title={label}>
              <Icon aria-hidden className="size-4" />
              <span>{text}</span>
              {label && <span className="sr-only">{label}</span>}
            </li>
          ))}
        </ul>
        <QuickActions recipe={recipe} servings={servings} />
      </div>
    </section>
  );
}

function IngredientLine({ line }: { line: RecipeLine }) {
  const { t, i18n } = useTranslation('recipes');
  const shown = shownLine(t, line, i18n.language);
  const amount = shown.amount && <strong className="font-semibold">{shown.amount}</strong>;
  return (
    <li className="flex gap-2 border-b border-border/60 py-2 last:border-0">
      <span className="min-w-0 flex-1">
        {shown.amountFirst ? amount : null}
        {shown.amount && shown.amountFirst ? ' ' : null}
        {shown.text}
        {shown.amount && !shown.amountFirst ? ' ' : null}
        {shown.amountFirst ? null : amount}
      </span>
      {line.optional && <span className="text-sm text-muted-foreground">{t('detail.optional')}</span>}
    </li>
  );
}

function Ingredients({
  recipe,
  servings,
  onServings,
  updating,
}: {
  recipe: Recipe;
  servings: number;
  onServings: (value: number) => void;
  updating: boolean;
}) {
  const { t } = useTranslation('recipes');
  return (
    <section aria-labelledby="ingredients-title" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="ingredients-title" className="text-xl font-semibold">
          {t('detail.ingredients')}
        </h2>
        <ServingsStepper value={servings} onChange={onServings} />
      </div>
      <p aria-live="polite" className="min-h-5 text-sm text-muted-foreground">
        {updating ? t('detail.updating') : ''}
      </p>
      {recipe.ingredients.length === 0 ? (
        <p className="text-muted-foreground">{t('detail.noIngredients')}</p>
      ) : (
        <div className={cn('flex flex-col gap-4', updating && 'opacity-60')}>
          {groupBySection(recipe.ingredients).map((section, index) => (
            <div key={`${index}-${section.group}`}>
              {section.group && <h3 className="mb-1 font-semibold">{section.group}</h3>}
              <ul>
                {section.items.map((line) => (
                  <IngredientLine key={line.id} line={line} />
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}
    </section>
  );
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

function StepList({ steps }: { steps: RecipeStep[] }) {
  // Numbering restarts in every section (PIANO.md §4.1).
  return (
    <ol className="flex flex-col gap-3">
      {steps.map((step, index) => (
        <li key={step.id} className="flex gap-3">
          <span
            aria-hidden
            className="flex size-7 shrink-0 items-center justify-center rounded-full bg-muted text-sm font-semibold"
          >
            {index + 1}
          </span>
          <p className="min-w-0 flex-1 pt-0.5 leading-relaxed">
            <StepText text={step.text} />
          </p>
        </li>
      ))}
    </ol>
  );
}

function Steps({ recipe }: { recipe: Recipe }) {
  const { t } = useTranslation('recipes');
  return (
    <section aria-labelledby="steps-title" className="flex flex-col gap-3">
      <h2 id="steps-title" className="text-xl font-semibold">
        {t('detail.steps')}
      </h2>
      {recipe.shown_servings !== recipe.servings && (
        <p role="note" className="rounded-xl bg-info-soft px-3 py-2 text-sm text-info">
          {t('detail.stepsServingsNote', { count: recipe.servings })}
        </p>
      )}
      {recipe.steps.length === 0 && <p className="text-muted-foreground">{t('detail.noSteps')}</p>}
      {groupBySection(recipe.steps).map((section, index) =>
        section.group ? (
          <details key={`${index}-${section.group}`} open className="group rounded-2xl border border-border">
            <summary className="flex min-h-touch cursor-pointer list-none items-center justify-between gap-2 px-4 font-semibold [&::-webkit-details-marker]:hidden">
              {section.group}
              <ChevronDown aria-hidden className="size-5 shrink-0 transition-transform group-open:rotate-180" />
            </summary>
            <div className="px-4 pb-4">
              <StepList steps={section.items} />
            </div>
          </details>
        ) : (
          <StepList key={`${index}-`} steps={section.items} />
        ),
      )}
    </section>
  );
}

function History({ recipe }: { recipe: Recipe }) {
  const { t, i18n } = useTranslation('recipes');
  const { stats } = recipe;
  return (
    <section aria-labelledby="history-title" className="flex flex-col gap-2">
      <h2 id="history-title" className="text-xl font-semibold">
        {t('detail.history')}
      </h2>
      <ul className="flex flex-wrap gap-2">
        <li>
          <Chip icon={<ChefHat aria-hidden />}>
            {stats.times_cooked > 0
              ? t('detail.timesCooked', { count: stats.times_cooked })
              : t('detail.neverCooked')}
          </Chip>
        </li>
        {stats.last_cooked_on && (
          <li>
            <Chip>{t('detail.lastCooked', { date: formatDay(stats.last_cooked_on, i18n.language) })}</Chip>
          </li>
        )}
        {stats.liked > 0 && (
          <li>
            <Chip tone="success" icon={<ThumbsUp aria-hidden />}>
              {t('detail.liked', { count: stats.liked })}
            </Chip>
          </li>
        )}
        {stats.disliked > 0 && (
          <li>
            <Chip tone="warning" icon={<ThumbsDown aria-hidden />}>
              {t('detail.disliked', { count: stats.disliked })}
            </Chip>
          </li>
        )}
        {stats.stars_avg !== null && (
          <li>
            <Chip icon={<Star aria-hidden />}>
              {t('detail.stars', {
                count: stats.stars_count,
                avg: new Intl.NumberFormat(i18n.language, { maximumFractionDigits: 1 }).format(stats.stars_avg),
              })}
            </Chip>
          </li>
        )}
      </ul>
    </section>
  );
}

/**
 * `/recipes/:id`: the recipe page (PIANO.md §4.1). On top, without scrolling at
 * 390×844: photo, title, time, servings, difficulty and the quick actions. Below:
 * ingredients with the servings selector ("− N +", `?servings=N`, display only),
 * steps by section, notes and history.
 */
export function RecipeDetailPage() {
  const { t } = useTranslation('recipes');
  const id = Number(useParams().id);
  const [servings, setServings] = useState<number | null>(null);
  const recipe = useRecipe(id, servings);

  if (recipe.isError && !recipe.data) {
    const missing = recipe.error instanceof ApiError && recipe.error.status === 404;
    return (
      <>
        <BackToRecipes />
        <EmptyState
          titleAs="h1"
          title={missing ? t('detail.notFound') : t('detail.loadError')}
          description={missing ? t('detail.notFoundDescription') : undefined}
        />
      </>
    );
  }
  if (!recipe.data) {
    return (
      <div aria-busy="true" className="flex flex-col gap-4">
        <span className="sr-only">{t('common:loading')}</span>
        <Skeleton className="aspect-video max-h-56 w-full rounded-2xl" />
        <Skeleton className="h-8 w-3/4" />
        <Skeleton className="h-11 w-1/2" />
      </div>
    );
  }

  const data = recipe.data;
  const shown = servings ?? data.servings;
  return (
    <article className="flex flex-col">
      <BackToRecipes />
      <Header recipe={data} servings={servings} />
      <div className="grid gap-8 md:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
        <Ingredients
          recipe={data}
          servings={shown}
          onServings={setServings}
          updating={recipe.isPlaceholderData}
        />
        <Steps recipe={data} />
      </div>
      {data.notes.trim() && (
        <section aria-labelledby="notes-title" className="mt-8 flex flex-col gap-2">
          <h2 id="notes-title" className="text-xl font-semibold">
            {t('detail.notes')}
          </h2>
          <p className="whitespace-pre-line leading-relaxed">{data.notes}</p>
        </section>
      )}
      <div className="mt-8">
        <History recipe={data} />
      </div>
    </article>
  );
}
