import { ChevronDown, ShoppingCart } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Button, Card, Chip, useToast } from '../../components/ui';
import { cn } from '../../lib/cn';
import { useAddStockToList } from './api';
import { productName, shortDay } from './format';
import type { StockLine } from './types';

/**
 * Section 5, the stocks: one row "Scorte · N" that opens the list (the one bought
 * longest ago first, ordered by the server), each with "aggiungi alla spesa" (it
 * becomes "sta finendo" and goes in the list; it does not leave the pantry).
 */
export function StockRow({ stock }: { stock: StockLine[] }) {
  const { t } = useTranslation('today');
  const [open, setOpen] = useState(false);
  if (stock.length === 0) return null;
  return (
    <section aria-label={t('stock.title')}>
      <Card>
        <button
          type="button"
          aria-expanded={open}
          aria-controls="today-stock-list"
          onClick={() => setOpen((value) => !value)}
          className="flex min-h-touch w-full items-center justify-between gap-2 px-4 py-2 text-left font-semibold"
        >
          {t('stock.row', { count: stock.length })}
          <ChevronDown aria-hidden className={cn('size-5 transition-transform', open && 'rotate-180')} />
        </button>
        {open && (
          <ul id="today-stock-list" aria-label={t('stock.title')} className="divide-y divide-border/70 border-t border-border/70">
            {stock.map((line) => (
              <StockItem key={line.item_key} line={line} />
            ))}
          </ul>
        )}
      </Card>
    </section>
  );
}

function StockItem({ line }: { line: StockLine }) {
  const { t, i18n } = useTranslation('today');
  const { toast } = useToast();
  const add = useAddStockToList();
  const name = productName(line, i18n.language);
  const onAdd = () =>
    add.mutate(line.item_key, {
      onSuccess: () => toast({ title: t('stock.added', { name }), tone: 'success' }),
      onError: () => toast({ title: t('errors.save'), tone: 'danger' }),
    });
  return (
    <li data-stock={line.item_key} className="flex items-center gap-3 px-4 py-2">
      <div className="flex min-w-0 flex-1 flex-col">
        <span className="truncate font-medium">{name}</span>
        <span className="text-sm text-muted-foreground">
          {line.last_purchase_on === null
            ? t('stock.neverBought')
            : t('stock.bought', { day: shortDay(line.last_purchase_on, i18n.language) })}
        </span>
      </div>
      {line.in_list ? (
        <Chip tone="info">{t('stock.inList')}</Chip>
      ) : (
        <Button
          variant="secondary"
          loading={add.isPending}
          onClick={onAdd}
          aria-label={t('stock.addLabel', { name })}
        >
          <ShoppingCart aria-hidden />
          {t('stock.add')}
        </Button>
      )}
    </li>
  );
}
