import { ArrowDown, ArrowUp, ListOrdered } from 'lucide-react';
import { useTranslation } from 'react-i18next';

import { Button, Sheet, Skeleton, useToast } from '../../components/ui';
import { useState } from 'react';
import { useAisles, useReorderAisles } from './api';
import { shoppingErrorText } from './format';

/**
 * "Reparti" (§4.6): the aisles in the order of the user's supermarket. Every tap on an
 * arrow saves at once (no "Salva"); the list follows the new order by itself.
 */
export function AislesSheet() {
  const { t } = useTranslation('shopping');
  const { toast } = useToast();
  const [open, setOpen] = useState(false);
  const aisles = useAisles(open);
  const reorder = useReorderAisles();
  const order = aisles.data ?? [];

  const move = (index: number, by: -1 | 1) => {
    const next = [...order];
    const [aisle] = next.splice(index, 1);
    next.splice(index + by, 0, aisle!);
    reorder.mutate(next, { onError: (error) => toast({ title: shoppingErrorText(t, error), tone: 'danger' }) });
  };

  return (
    <Sheet
      open={open}
      onOpenChange={setOpen}
      title={t('aisles.title')}
      description={t('aisles.description')}
      trigger={
        <Button variant="secondary" size="icon" aria-label={t('aisles.open')}>
          <ListOrdered aria-hidden />
        </Button>
      }
    >
      {aisles.data === undefined ? (
        <Skeleton className="h-40 w-full rounded-2xl" />
      ) : (
        <ol aria-label={t('aisles.label')} className="flex flex-col gap-1">
          {order.map((aisle, index) => (
            <li key={aisle} className="flex items-center gap-1 rounded-xl px-2 hover:bg-muted">
              <span className="min-w-0 flex-1 truncate">{t(`aisles.${aisle}`, { defaultValue: aisle })}</span>
              <Button
                variant="ghost"
                size="icon"
                aria-label={t('aisles.up', { aisle: t(`aisles.${aisle}`, { defaultValue: aisle }) })}
                disabled={index === 0 || reorder.isPending}
                onClick={() => move(index, -1)}
              >
                <ArrowUp aria-hidden />
              </Button>
              <Button
                variant="ghost"
                size="icon"
                aria-label={t('aisles.down', { aisle: t(`aisles.${aisle}`, { defaultValue: aisle }) })}
                disabled={index === order.length - 1 || reorder.isPending}
                onClick={() => move(index, 1)}
              >
                <ArrowDown aria-hidden />
              </Button>
            </li>
          ))}
        </ol>
      )}
    </Sheet>
  );
}
