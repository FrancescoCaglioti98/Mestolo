import { Sparkles } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';

import { Button, Card } from '../../components/ui';
import { localToday } from '../../lib/today';
import { expiryKey, planWeekPath, productName, weekday } from './format';
import { HomeSection } from './HomeSection';
import type { ExpiringProduct } from './types';

/**
 * Section 4, the products expiring within 5 days (D4), with "Proponimi qualcosa che li
 * usa": a plain link to the plan week chosen by the server. The products are already
 * the automatic ingredients to use of that week (T23): nothing is written.
 */
export function ExpiringSection({ items, proposalWeek }: { items: ExpiringProduct[]; proposalWeek: string }) {
  const { t, i18n } = useTranslation('today');
  if (items.length === 0) return null;
  const today = localToday();
  return (
    <HomeSection id="today-expiring" title={t('expiring.title')}>
      <Card className="flex flex-col gap-2 p-4">
        <ul aria-label={t('expiring.title')} className="flex flex-col gap-1">
          {items.map((item) => (
            <li key={item.item_key} data-expiring={item.item_key} className="flex justify-between gap-3">
              <span className="truncate font-medium">{productName(item, i18n.language)}</span>
              <span className="shrink-0 text-sm text-warning">
                {t(expiryKey(today, item.expires_on), { day: weekday(item.expires_on, i18n.language) })}
              </span>
            </li>
          ))}
        </ul>
        <Button asChild variant="secondary" className="self-start">
          <Link to={planWeekPath(proposalWeek, today)}>
            <Sparkles aria-hidden />
            {t('expiring.propose')}
          </Link>
        </Button>
      </Card>
    </HomeSection>
  );
}
