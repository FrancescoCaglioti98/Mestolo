import { Clock } from 'lucide-react';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Input, Skeleton } from '../../components/ui';
import { useDebouncedValue } from '../../lib/useDebouncedValue';
import { EMPTY_FILTERS, useRecipes } from '../recipes/api';
import { formatMinutes } from '../recipes/format';

/** How many recipes the picker lists at once: the search narrows the rest. */
export const PICKER_LIMIT = 8;

/**
 * Recipe selector of the slot sheet: the same search as the recipe list (name or
 * ingredient, `GET /api/recipes?q=`). One tap on a recipe chooses it.
 */
export function RecipePicker({ onPick, disabled }: { onPick: (recipeId: number) => void; disabled: boolean }) {
  const { t } = useTranslation(['plan', 'recipes']);
  const [query, setQuery] = useState('');
  const q = useDebouncedValue(query, 250);
  const filters = useMemo(() => ({ ...EMPTY_FILTERS, q }), [q]);
  const recipes = useRecipes(filters);
  const items = recipes.data ?? [];

  return (
    <div className="flex flex-col gap-2">
      <Input
        type="search"
        label={t('plan:picker.search')}
        placeholder={t('recipes:search.placeholder')}
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        autoComplete="off"
      />
      {recipes.isPending ? (
        <div aria-busy="true" className="flex flex-col gap-2">
          <span className="sr-only">{t('common:loading')}</span>
          <Skeleton className="h-11 w-full" />
          <Skeleton className="h-11 w-full" />
        </div>
      ) : items.length === 0 ? (
        <p className="py-2 text-sm text-muted-foreground">
          {recipes.isError ? t('plan:picker.error') : q.trim() ? t('plan:picker.noResults') : t('plan:picker.empty')}
        </p>
      ) : (
        <ul aria-label={t('plan:picker.results')} className={recipes.isPlaceholderData ? 'opacity-60' : undefined}>
          {items.slice(0, PICKER_LIMIT).map((recipe) => (
            <li key={recipe.id}>
              <button
                type="button"
                disabled={disabled}
                onClick={() => onPick(recipe.id)}
                className="flex min-h-touch w-full items-center gap-3 rounded-xl px-2 py-2 text-left hover:bg-muted disabled:opacity-50"
              >
                <span className="min-w-0 flex-1 font-medium">{recipe.title}</span>
                {recipe.total_min !== null && (
                  <span className="inline-flex shrink-0 items-center gap-1 text-sm text-muted-foreground">
                    <Clock aria-hidden className="size-4" />
                    {formatMinutes(t, recipe.total_min)}
                  </span>
                )}
              </button>
            </li>
          ))}
        </ul>
      )}
      {items.length > PICKER_LIMIT && <p className="text-sm text-muted-foreground">{t('plan:picker.more')}</p>}
    </div>
  );
}
