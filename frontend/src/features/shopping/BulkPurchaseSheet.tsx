import { Check } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Button, Sheet, useToast } from '../../components/ui';
import { cn } from '../../lib/cn';
import { useBulkPurchase } from './api';
import { itemName, quantitiesText, shoppingErrorText } from './format';
import type { ShoppingItem } from './types';

/**
 * "Ho fatto la spesa" (D1): the items still to buy ("Controlla" without an answer
 * included, §4.7), all selected; a tap removes what was not found; "Conferma" marks the
 * rest bought with the rules of the tick (prefilled quantities, changeable in the cart).
 */
export function BulkPurchaseSheet({ items }: { items: ShoppingItem[] }) {
  const { t, i18n } = useTranslation('shopping');
  const { toast } = useToast();
  const bulk = useBulkPurchase();
  const [open, setOpen] = useState(false);
  const [left, setLeft] = useState<ReadonlySet<string>>(new Set());
  const selected = items.filter((item) => !left.has(item.key));

  const toggle = (key: string) =>
    setLeft((current) => {
      const next = new Set(current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });

  const confirm = () =>
    bulk.mutate(
      selected.map((item) => item.key),
      {
        onSuccess: () => {
          setOpen(false);
          toast({ title: t('bulk.done', { count: selected.length }), tone: 'success' });
        },
        onError: (error) => toast({ title: shoppingErrorText(t, error), tone: 'danger' }),
      },
    );

  return (
    <Sheet
      open={open}
      onOpenChange={(value) => {
        setOpen(value);
        if (value) setLeft(new Set());
      }}
      title={t('bulk.title')}
      description={t('bulk.description')}
      // Mounted even with nothing to buy (only the button goes): its toast must survive the
      // list that empties after "Conferma".
      trigger={items.length > 0 ? <Button>{t('bulk.open')}</Button> : undefined}
      footer={
        <Button loading={bulk.isPending} disabled={selected.length === 0} onClick={confirm}>
          {t('bulk.confirm', { count: selected.length })}
        </Button>
      }
    >
      <ul aria-label={t('bulk.label')} className="flex flex-col gap-1">
        {items.map((item) => {
          const on = !left.has(item.key);
          const quantity = item.prefill
            ? quantitiesText(t, [item.prefill.shown], i18n.language)
            : quantitiesText(t, item.quantity, i18n.language);
          return (
            <li key={item.key}>
              <button
                type="button"
                role="checkbox"
                aria-checked={on}
                onClick={() => toggle(item.key)}
                className="flex min-h-touch w-full items-center gap-3 rounded-xl px-2 text-left hover:bg-muted"
              >
                <span
                  aria-hidden
                  className={cn(
                    'flex size-6 shrink-0 items-center justify-center rounded-md border-2 [&_svg]:size-4',
                    on ? 'border-primary bg-primary text-primary-foreground' : 'border-border',
                  )}
                >
                  {on && <Check />}
                </span>
                <span className={cn('min-w-0 flex-1 truncate', !on && 'text-muted-foreground line-through')}>
                  {itemName(item, i18n.language)}
                </span>
                {quantity && <span className="shrink-0 text-sm text-muted-foreground">{quantity}</span>}
              </button>
            </li>
          );
        })}
      </ul>
    </Sheet>
  );
}
