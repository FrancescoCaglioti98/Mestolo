import { ChefHat } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';

import { Button, Card, Chip } from '../../components/ui';
import { HomeSection } from './HomeSection';
import type { HomeMeal } from './types';

/**
 * Section 1, "Cosa si cucina oggi" (PIANO.md §4.9): lunch and dinner of today, with
 * "Cucina ora" when it applies (`can_cook`, decided by the server). One short row each.
 */
export function TodayMeals({ meals }: { meals: HomeMeal[] }) {
  const { t } = useTranslation('today');
  if (meals.length === 0) return null;
  return (
    <HomeSection id="today-meals" title={t('meals.title')}>
      <Card>
        <ul aria-label={t('meals.title')} className="divide-y divide-border/70">
          {meals.map((meal) => (
            <li key={meal.slot_id} data-meal={meal.slot_id} className="flex items-center gap-3 px-4 py-2">
              <div className="flex min-w-0 flex-1 flex-col">
                <span className="flex items-center gap-2 text-sm text-muted-foreground">
                  {t(`meals.${meal.meal}`)}
                  {meal.kind === 'leftover' && <Chip>{t('meals.leftover')}</Chip>}
                </span>
                {meal.recipe.deleted ? (
                  <span className="truncate font-medium">{meal.recipe.title}</span>
                ) : (
                  <Link
                    to={`/recipes/${meal.recipe.id}`}
                    className="flex min-h-touch items-center truncate font-medium hover:underline"
                  >
                    <span className="truncate">{meal.recipe.title}</span>
                  </Link>
                )}
              </div>
              {meal.can_cook && (
                <Button asChild variant="primary">
                  <Link
                    to={`/cook/${meal.recipe.id}?slot=${meal.slot_id}`}
                    aria-label={t('meals.cookLabel', { title: meal.recipe.title })}
                  >
                    <ChefHat aria-hidden />
                    {t('meals.cook')}
                  </Link>
                </Button>
              )}
            </li>
          ))}
        </ul>
      </Card>
    </HomeSection>
  );
}
