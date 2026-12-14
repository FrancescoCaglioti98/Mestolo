import { BookOpen, Clock, Heart, ImageOff, PenLine, Plus, Search, SearchX } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useLocation, useNavigationType, useSearchParams } from 'react-router-dom';

import { Button, Card, Chip, ChipButton, EmptyState, Input, PageHeader, Skeleton } from '../../components/ui';
import { useDebouncedValue } from '../../lib/useDebouncedValue';
import { LoadDemoButton } from '../demo/LoadDemoButton';
import { ImportFromLinkButton } from '../recipeImport/ImportRecipePage';
import {
  EMPTY_FILTERS,
  filtersFromParams,
  filtersToParams,
  hasNoFilters,
  useCategories,
  useRecipes,
} from './api';
import { formatMinutes } from './format';
import { FLAG_FILTERS, type RecipeFilters, type RecipeSummary } from './types';

const SEARCH_DEBOUNCE_MS = 250;

/** `state` of the navigations made by this page (search field, chips, "Togli i filtri"). */
const OWN_NAVIGATION = { recipeList: true } as const;

function isOwnNavigation(state: unknown): boolean {
  return typeof state === 'object' && state !== null && (state as Record<string, unknown>).recipeList === true;
}

function RecipeRow({ recipe }: { recipe: RecipeSummary }) {
  const { t } = useTranslation('recipes');
  const meta = [t(`categories.${recipe.category}`)];
  if (recipe.total_min !== null) meta.push(formatMinutes(t, recipe.total_min));
  return (
    // min-w-0: a grid item is as wide as its content, and a long title (truncated, no
    // wrap) would widen the whole page on the phone (found with the demo data, T53).
    <li className="min-w-0">
      <Card asChild>
        <Link to={`/recipes/${recipe.id}`} className="flex min-h-touch items-center gap-3 p-2 pr-3">
          <div className="size-16 shrink-0 overflow-hidden rounded-xl bg-muted">
            {recipe.photo_url ? (
              <img src={recipe.photo_url} alt="" loading="lazy" className="size-full object-cover" />
            ) : (
              <div aria-hidden className="flex size-full items-center justify-center text-muted-foreground">
                <ImageOff className="size-5 opacity-60" />
              </div>
            )}
          </div>
          <div className="flex min-w-0 flex-1 flex-col gap-1">
            <span className="truncate font-semibold">{recipe.title}</span>
            <span className="inline-flex items-center gap-1.5 text-sm text-muted-foreground">
              {recipe.total_min !== null && <Clock aria-hidden className="size-4" />}
              {meta.join(' · ')}
            </span>
          </div>
          {recipe.to_try && <Chip tone="info">{t('badges.to_try')}</Chip>}
          {recipe.is_favorite && (
            <span className="text-primary">
              <Heart aria-hidden className="size-5 fill-current" />
              <span className="sr-only">{t('badges.favorite')}</span>
            </span>
          )}
        </Link>
      </Card>
    </li>
  );
}

function FilterChips({
  filters,
  onChange,
}: {
  filters: RecipeFilters;
  onChange: (filters: RecipeFilters) => void;
}) {
  const { t } = useTranslation('recipes');
  const categories = useCategories();
  return (
    // One scrolling row on the phone (the page itself never scrolls sideways), wrapped on desktop.
    <div
      role="group"
      aria-label={t('filters.label')}
      className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1 md:mx-0 md:flex-wrap md:px-0"
    >
      {FLAG_FILTERS.map((flag) => (
        <ChipButton
          key={flag}
          className="shrink-0"
          selected={filters[flag]}
          onClick={() => onChange({ ...filters, [flag]: !filters[flag] })}
        >
          {t(`filters.${flag}`)}
        </ChipButton>
      ))}
      {(categories.data ?? []).map((category) => (
        <ChipButton
          key={category}
          className="shrink-0"
          selected={filters.category === category}
          onClick={() => onChange({ ...filters, category: filters.category === category ? null : category })}
        >
          {t(`categories.${category}`)}
        </ChipButton>
      ))}
    </div>
  );
}

function NewRecipeButton({ variant = 'primary' }: { variant?: 'primary' | 'secondary' }) {
  const { t } = useTranslation('recipes');
  return (
    <Button asChild variant={variant}>
      <Link to="/recipes/new">
        <Plus aria-hidden />
        {t('new')}
      </Link>
    </Button>
  );
}

/**
 * `/recipes`: the recipe book (PIANO.md §4.1). One search field for name and
 * ingredient, quick filter chips; search and filters live in the URL, so going back
 * from a recipe finds the same list.
 */
export function RecipeListPage() {
  const { t } = useTranslation('recipes');
  const [params, setParams] = useSearchParams();
  const filters = filtersFromParams(params);
  const [text, setText] = useState(filters.q);
  const q = useDebouncedValue(text, SEARCH_DEBOUNCE_MS);

  const setFilters = (next: RecipeFilters) =>
    setParams(filtersToParams(next), { replace: true, state: OWN_NAVIGATION });

  // A navigation from outside this page (the "Ricette" link, back/forward of the
  // browser) brings its own search: the field shows it and drops what was being typed.
  // Our own navigations keep the field, which may already be ahead of the URL.
  const location = useLocation();
  const navigationType = useNavigationType();
  const [seenKey, setSeenKey] = useState(location.key);
  if (location.key !== seenKey) {
    setSeenKey(location.key);
    if (navigationType === 'POP' || !isOwnNavigation(location.state)) setText(filters.q);
  }

  // The typed search goes to the URL once the user pauses: only when the debounced
  // value has caught up with the field (an old value never overwrites a navigation)
  // and differs from the URL.
  useEffect(() => {
    if (q !== text || q.trim() === filters.q.trim()) return;
    setParams((current) => filtersToParams({ ...filtersFromParams(current), q }), {
      replace: true,
      state: OWN_NAVIGATION,
    });
  }, [q, text, filters.q, setParams]);

  const recipes = useRecipes(filters);
  const items = recipes.data;
  // Results of an older search or from before a change: say so (Lezioni §5).
  const updating = recipes.isPlaceholderData || (recipes.isFetching && !recipes.isLoading);

  let content;
  if (recipes.isLoading || items === undefined) {
    content = recipes.isError ? (
      <div role="alert" className="flex flex-col items-start gap-3 rounded-2xl bg-danger-soft p-4 text-sm">
        <p className="text-danger">{t('list.loadError')}</p>
        <Button variant="secondary" onClick={() => void recipes.refetch()}>
          {t('list.retry')}
        </Button>
      </div>
    ) : (
      <div aria-busy="true" className="flex flex-col gap-3">
        <span className="sr-only">{t('common:loading')}</span>
        {[0, 1, 2].map((key) => (
          <Skeleton key={key} className="h-20 w-full rounded-2xl" />
        ))}
      </div>
    );
  } else if (items.length === 0 && hasNoFilters(filters) && !updating) {
    // "Carica dati di esempio" (T53): only here, with an empty recipe book.
    content = (
      <EmptyState
        icon={<BookOpen aria-hidden />}
        title={t('empty.title')}
        description={t('empty.description')}
        actions={
          <>
            <ImportFromLinkButton variant="primary" />
            <Button asChild variant="secondary">
              <Link to="/recipes/new">
                <PenLine aria-hidden />
                {t('empty.write')}
              </Link>
            </Button>
            <LoadDemoButton />
          </>
        }
      />
    );
  } else if (items.length === 0) {
    content = (
      <EmptyState
        icon={<SearchX aria-hidden />}
        title={t('noResults.title')}
        description={t('noResults.description')}
        actions={
          <Button
            variant="secondary"
            onClick={() => {
              setText('');
              setFilters(EMPTY_FILTERS);
            }}
          >
            {t('filters.clear')}
          </Button>
        }
      />
    );
  } else {
    content = (
      <ul aria-label={t('list.results')} className="grid gap-3 md:grid-cols-2">
        {items.map((recipe) => (
          <RecipeRow key={recipe.id} recipe={recipe} />
        ))}
      </ul>
    );
  }

  return (
    <>
      <PageHeader
        title={t('title')}
        actions={
          <>
            <ImportFromLinkButton />
            <NewRecipeButton />
          </>
        }
      />
      <div className="mb-4 flex flex-col gap-3">
        <div className="relative">
          <Search aria-hidden className="pointer-events-none absolute left-3.5 top-3 size-5 text-muted-foreground" />
          <Input
            label={t('search.label')}
            hideLabel
            type="search"
            enterKeyHint="search"
            placeholder={t('search.placeholder')}
            value={text}
            onChange={(event) => setText(event.target.value)}
            className="[&_input]:pl-10"
            maxLength={200}
          />
        </div>
        <FilterChips filters={filters} onChange={setFilters} />
      </div>
      <p aria-live="polite" className="mb-2 min-h-5 text-sm text-muted-foreground">
        {updating ? t('list.updating') : ''}
      </p>
      <div className={updating ? 'opacity-60 transition-opacity' : undefined}>{content}</div>
    </>
  );
}
