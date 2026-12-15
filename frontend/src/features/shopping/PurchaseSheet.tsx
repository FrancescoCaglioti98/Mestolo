import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Button, Input, Sheet, useToast } from '../../components/ui';
import { formatNumber } from '../../lib/quantity';
import { parseAmount } from '../pantry/format';
import { QuantityField, type QuantityValue } from '../pantry/QuantityField';
import { useUpdatePurchase } from './api';
import { itemName, shoppingErrorText } from './format';
import type { PurchaseUnit, ShoppingItem, TypedQuantity } from './types';

function initialValue(item: ShoppingItem, language: string): QuantityValue {
  const purchase = item.purchase;
  const unit = (item.units as string[]).includes(purchase?.unit ?? '')
    ? (purchase!.unit as PurchaseUnit)
    : (item.units[0] ?? 'piece');
  const text = purchase?.amount != null ? formatNumber(purchase.amount, language) : '';
  return { text, unit };
}

/**
 * The arrow on an item in the cart (§4.6, "Spunta"): change the bought quantity in
 * pieces, weight or packs (pieces per pack optional), or empty it. Optional: the
 * prefilled quantity is already in the pantry.
 */
export function PurchaseSheet({ item, onClose }: { item: ShoppingItem; onClose: () => void }) {
  const { t, i18n } = useTranslation('shopping');
  const { toast } = useToast();
  const update = useUpdatePurchase();
  const [value, setValue] = useState<QuantityValue>(() => initialValue(item, i18n.language));
  const [packSize, setPackSize] = useState('');
  const [invalid, setInvalid] = useState(false);
  const name = itemName(item, i18n.language);
  const cartId = item.purchase!.cart_id;

  const send = (quantity: TypedQuantity | null) =>
    update.mutate(
      { cartId, quantity },
      {
        // No success toast: the cart row shows the new quantity at once, and a toast would
        // cover that row and its "Annulla" (FIX-19).
        onSuccess: onClose,
        onError: (error) => toast({ title: shoppingErrorText(t, error), tone: 'danger' }),
      },
    );

  const save = () => {
    const amount = parseAmount(value.text);
    const size = value.unit === 'pack' ? parseAmount(packSize) : null;
    if (amount === null || (value.unit === 'pack' && packSize.trim() !== '' && size === null)) {
      setInvalid(true);
      return;
    }
    send({ amount, unit: value.unit, ...(size !== null ? { pack_size: size } : {}) });
  };

  return (
    <Sheet
      open
      onOpenChange={(open) => !open && onClose()}
      title={`${t('purchase.title')} ${name}`}
      description={t('purchase.hint')}
      footer={
        <>
          <Button variant="secondary" disabled={update.isPending} onClick={() => send(null)}>
            {t('purchase.clear')}
          </Button>
          <Button loading={update.isPending} onClick={save}>
            {t('purchase.save')}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-4">
        <QuantityField
          label={t('purchase.quantity')}
          value={value}
          units={item.units}
          onChange={(next) => {
            setInvalid(false);
            setValue(next);
          }}
        />
        {value.unit === 'pack' && (
          <Input
            label={t('purchase.packSize')}
            inputMode="decimal"
            className="w-48"
            value={packSize}
            onChange={(event) => setPackSize(event.target.value)}
          />
        )}
        {invalid && (
          <p role="alert" className="text-sm text-danger">
            {t('purchase.invalid')}
          </p>
        )}
      </div>
    </Sheet>
  );
}
