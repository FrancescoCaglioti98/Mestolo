import { CalendarX, Check, CircleSlash, TrendingDown } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Button, Chip, ChipButton, Input, Sheet, useToast } from '../../components/ui';
import { formatQuantity } from '../../lib/quantity';
import { usePantryEvent, usePatchProduct } from './api';
import { parseAmount, productName, productUnits, saveErrorMessage, stateChip } from './format';
import { QuantityField, type QuantityValue } from './QuantityField';
import type { PantryAnswer, PantryItem, ProductPatch } from './types';

/**
 * The sheet of a product (§4.8): answers in one tap ("Finito", "Ce l'ho", "Sta finendo"
 * for staples), then the optional details: staple yes/no, fresh / long-life, expiry date
 * typed by hand, "ne ho circa…". Nothing here is required.
 */
export function ProductSheet({ item, onClose }: { item: PantryItem; onClose: () => void }) {
  const { t, i18n } = useTranslation('pantry');
  const { toast } = useToast();
  const name = productName(item, i18n.language);
  const answer = usePantryEvent(item.item_key);
  const patch = usePatchProduct(item.item_key);
  const [amount, setAmount] = useState<QuantityValue>({ text: '', unit: item.unit });
  const chip = stateChip(item);
  const onError = (error: unknown) => toast({ title: saveErrorMessage(error, t), tone: 'danger' });

  const reply = (type: PantryAnswer) =>
    answer.mutate(
      { type },
      {
        onSuccess: () => {
          toast({ title: t(`done.${type}`, { name }), tone: 'success' });
          onClose();
        },
        onError,
      },
    );

  const change = (changes: ProductPatch) =>
    patch.mutate(changes, {
      onSuccess: () => toast({ title: t('done.saved', { name }), tone: 'success' }),
      onError,
    });

  const typed = parseAmount(amount.text);
  const saveAmount = () => {
    if (typed === null) return;
    answer.mutate(
      { type: 'manual_set', quantity: { amount: typed, unit: amount.unit } },
      {
        onSuccess: () => {
          toast({ title: t('done.manual_set', { name }), tone: 'success' });
          setAmount({ ...amount, text: '' });
        },
        onError,
      },
    );
  };

  return (
    <Sheet
      open
      onOpenChange={(open) => !open && onClose()}
      title={name}
      description={
        <span className="flex flex-wrap items-center gap-2">
          <Chip tone={chip.tone}>{t(`state.${chip.key}`)}</Chip>
          {item.shown && <span>{t('about', { quantity: formatQuantity(t, item.shown, i18n.language) })}</span>}
        </span>
      }
    >
      <div className="flex flex-col gap-5">
        <div role="group" aria-label={t('sheet.answers')} className="grid grid-cols-2 gap-2">
          <Button variant="secondary" loading={answer.isPending} onClick={() => reply('finished')}>
            <CircleSlash aria-hidden />
            {t('sheet.finished')}
          </Button>
          <Button variant="secondary" loading={answer.isPending} onClick={() => reply('have')}>
            <Check aria-hidden />
            {t('sheet.have')}
          </Button>
          {item.is_stock && (
            <Button variant="secondary" loading={answer.isPending} onClick={() => reply('running_low')}>
              <TrendingDown aria-hidden />
              {t('sheet.runningLow')}
            </Button>
          )}
        </div>

        <section aria-label={t('sheet.details')} className="flex flex-col gap-4 border-t border-border pt-4">
          <div className="flex flex-wrap gap-2">
            <ChipButton selected={item.is_stock} onClick={() => change({ is_stock: !item.is_stock })}>
              {t('sheet.stock')}
            </ChipButton>
            <ChipButton selected={item.kind === 'fresh'} onClick={() => change({ kind: 'fresh' })}>
              {t('sheet.fresh')}
            </ChipButton>
            <ChipButton selected={item.kind === 'long_life'} onClick={() => change({ kind: 'long_life' })}>
              {t('sheet.longLife')}
            </ChipButton>
          </div>

          <div className="flex items-end gap-2">
            <Input
              type="date"
              label={t('sheet.expiry')}
              className="flex-1"
              value={item.expires_on ?? ''}
              onChange={(event) => event.target.value && change({ expires_on: event.target.value })}
            />
            {item.expires_on && (
              <Button
                variant="ghost"
                size="icon"
                aria-label={t('sheet.removeExpiry')}
                onClick={() => change({ expires_on: null })}
              >
                <CalendarX aria-hidden />
              </Button>
            )}
          </div>

          <div className="flex flex-wrap items-end gap-2">
            <QuantityField label={t('sheet.about')} value={amount} units={productUnits(item)} onChange={setAmount} />
            <Button variant="secondary" disabled={typed === null} loading={answer.isPending} onClick={saveAmount}>
              {t('sheet.saveAmount')}
            </Button>
          </div>
          <p className="text-sm text-muted-foreground">{t('sheet.hint')}</p>
        </section>
      </div>
    </Sheet>
  );
}
