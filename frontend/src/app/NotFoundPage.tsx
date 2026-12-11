import { SearchX } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';

import { Button, EmptyState } from '../components/ui';

export function NotFoundPage() {
  const { t } = useTranslation('common');
  return (
    <EmptyState
      className="mt-6"
      icon={<SearchX aria-hidden />}
      titleAs="h1"
      title={t('notFound.title')}
      actions={
        <Button asChild variant="secondary">
          <Link to="/">{t('notFound.backHome')}</Link>
        </Button>
      }
    />
  );
}
