import { Construction } from 'lucide-react';
import { useTranslation } from 'react-i18next';

import { EmptyState, PageHeader } from '../../components/ui';
import { MealCardsSection } from '../cards/MealCardsSection';

/**
 * Provisional "Oggi" page (T50): the home is T51's (PIANO.md §4.9). Until then it shows
 * only the cards of the meals just done — the place where they can be used today — and
 * the "in arrivo" notice for the rest. T51 replaces this page and keeps
 * `MealCardsSection` as section 2 of the home.
 */
export function TodayPage() {
  const { t } = useTranslation('common');
  return (
    <>
      <PageHeader title={t('nav.today')} />
      <div className="flex flex-col gap-6">
        <MealCardsSection />
        <EmptyState
          icon={<Construction aria-hidden />}
          title={t('placeholder.title')}
          description={t('placeholder.description')}
        />
      </div>
    </>
  );
}
