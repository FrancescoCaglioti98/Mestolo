import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';

export function NotFoundPage() {
  const { t } = useTranslation('common');
  return (
    <section className="space-y-4">
      <h1 className="text-2xl font-semibold">{t('notFound.title')}</h1>
      <Link className="underline" to="/">
        {t('notFound.backHome')}
      </Link>
    </section>
  );
}
