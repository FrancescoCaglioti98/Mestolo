import { Construction } from 'lucide-react';
import { useTranslation } from 'react-i18next';

import { EmptyState, PageHeader } from '../components/ui';
import type { SectionId } from './navigation';

/**
 * Temporary page of a section that does not exist yet (T04). The task that
 * builds the section replaces it in `features/<section>/routes.tsx`.
 */
export function PlaceholderPage({ section }: { section: SectionId }) {
  const { t } = useTranslation('common');
  return (
    <>
      <PageHeader title={t(`nav.${section}`)} />
      <EmptyState
        icon={<Construction aria-hidden />}
        title={t('placeholder.title')}
        description={t('placeholder.description')}
      />
    </>
  );
}
