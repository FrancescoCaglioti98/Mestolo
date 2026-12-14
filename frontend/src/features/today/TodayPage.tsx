import { CalendarDays } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';

import { Button, EmptyState, PageHeader } from '../../components/ui';
import { useMealCards } from '../cards/api';
import { MealCardsSection } from '../cards/MealCardsSection';
import { useHome } from './api';
import { ExpiringSection } from './ExpiringSection';
import { StockRow } from './StockRow';
import { TodayMeals } from './TodayMeals';
import { UrgentQuestions } from './UrgentQuestions';

/**
 * `/`: the home "Oggi" (PIANO.md §4.9). Short, in this order, every empty section hidden:
 * 1. what is cooked today (with "Cucina ora"); 2. the cards of the meals just done (T50);
 * 3. at most 2 urgent questions; 4. the products expiring, with "Proponimi qualcosa che li
 * usa"; 5. the stocks in one expandable row. Nothing here is mandatory and nothing is
 * decided by the client: what to show comes from `GET /api/home` and `GET /api/cards`.
 */
export function TodayPage() {
  const { t } = useTranslation(['common', 'today']);
  const home = useHome();
  const cards = useMealCards();
  const data = home.data;
  const empty =
    data !== undefined &&
    cards.data !== undefined &&
    data.meals.length === 0 &&
    cards.data.length === 0 &&
    data.questions.length === 0 &&
    data.expiring.length === 0 &&
    data.stock.length === 0;

  return (
    <>
      <PageHeader title={t('common:nav.today')} className="mb-4" />
      {home.isError && <p className="mb-4 text-sm text-danger">{t('today:errors.load')}</p>}
      {/* Phone: one column in the order of §4.9. Computer: meals and cards on the left,
          the pantry (questions, expiring, stocks) on the right, same DOM order. */}
      <div className="flex flex-col gap-5 lg:grid lg:grid-cols-2 lg:items-start lg:gap-8">
        <div className="flex flex-col gap-5 empty:hidden">
          {data && <TodayMeals meals={data.meals} />}
          <MealCardsSection />
        </div>
        {data && (
          <div className="flex flex-col gap-5 empty:hidden">
            <UrgentQuestions questions={data.questions} />
            <ExpiringSection items={data.expiring} proposalWeek={data.proposal_week} />
            <StockRow stock={data.stock} />
          </div>
        )}
        {empty && (
          <EmptyState
            className="lg:col-span-2"
            icon={<CalendarDays aria-hidden />}
            title={t('today:empty.title')}
            description={t('today:empty.description')}
            actions={
              <Button asChild variant="secondary">
                <Link to="/plan">{t('today:empty.plan')}</Link>
              </Button>
            }
          />
        )}
      </div>
    </>
  );
}
