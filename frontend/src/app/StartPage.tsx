import { useQuery } from '@tanstack/react-query';
import { useTranslation } from 'react-i18next';

import { apiGet } from '../lib/api';
import { queryKeys } from '../lib/queryKeys';

interface Health {
  status: 'ok';
}

/** Minimal start page of the scaffold, replaced by the home "Oggi" when a feature owns `/`. */
export function StartPage() {
  const { t } = useTranslation('common');
  const health = useQuery({
    queryKey: [...queryKeys.system, 'health'],
    queryFn: () => apiGet<Health>('/health'),
    retry: false,
  });
  const status = health.isPending ? 'checking' : health.data?.status === 'ok' ? 'ok' : 'down';
  return (
    <section className="space-y-2">
      <h1 className="text-3xl font-semibold">{t('appName')}</h1>
      <p>{t('start.tagline')}</p>
      <p data-testid="backend-status" data-status={status} role="status">
        {t(`start.backend.${status}`)}
      </p>
    </section>
  );
}
