import { Sparkles } from 'lucide-react';
import { useTranslation } from 'react-i18next';

import { Button, useToast } from '../../components/ui';
import { useLoadDemo } from './api';

/**
 * "Carica dati di esempio", in the empty state of the recipe book only (PIANO.md §5.1):
 * one tap fills recipes, plan, pantry and ratings, so every page has something to show.
 */
export function LoadDemoButton() {
  const { t } = useTranslation('demo');
  const { toast } = useToast();
  const load = useLoadDemo({
    onSuccess: () => toast({ title: t('done'), tone: 'success' }),
    onError: () => toast({ title: t('failed'), tone: 'danger' }),
  });
  return (
    <Button variant="secondary" loading={load.isPending} onClick={() => load.mutate()}>
      {!load.isPending && <Sparkles aria-hidden />}
      {t('load')}
    </Button>
  );
}
