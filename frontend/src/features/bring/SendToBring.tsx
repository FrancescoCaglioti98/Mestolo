import { Send } from 'lucide-react';
import { useTranslation } from 'react-i18next';

import { Button, useToast } from '../../components/ui';
import { useSettings } from '../settings/api';
import type { ShoppingItem } from '../shopping/types';
import { useSendToBring } from './api';
import { bringErrorText, bringItems } from './format';

/**
 * "Invia a Bring!" (PIANO.md §4.12, D2): one tap sends the items to buy and the
 * "Controlla" ones without an answer to the Bring! list of the settings. Never
 * automatic. Only when the server has the Bring! credentials; with nothing to buy only
 * the button goes (the component stays mounted, so its toast still appears). Under the
 * button, always, the line that says what does not come back. An error of Bring! is a
 * toast: the list in Mestolo does not change.
 */
export function SendToBring({ items }: { items: ShoppingItem[] }) {
  const { t, i18n } = useTranslation('bring');
  const { toast } = useToast();
  const settings = useSettings();
  const send = useSendToBring();
  if (!settings.data?.bring_available || items.length === 0) return null;

  const onSend = () =>
    send.mutate(bringItems(t, items, i18n.language), {
      onSuccess: (result) =>
        toast({ title: t('send.done', { count: result.sent, list: result.list.name }), tone: 'success' }),
      onError: (error) => toast({ title: bringErrorText(t, error), tone: 'danger' }),
    });

  return (
    <div className="mb-3 flex flex-col items-start gap-1">
      <Button variant="secondary" loading={send.isPending} onClick={onSend}>
        <Send aria-hidden />
        {t('send.action')}
      </Button>
      <p className="text-sm text-muted-foreground">{t('send.oneWay')}</p>
    </div>
  );
}
