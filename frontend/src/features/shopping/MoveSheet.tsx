import { useTranslation } from 'react-i18next';

import { ChipButton, Sheet, Skeleton, useToast } from '../../components/ui';
import { useAisles, useMoveItem } from './api';
import { itemName, shoppingErrorText } from './format';
import type { ShoppingItem } from './types';

/** "Sposta in un altro reparto" (§4.6): one tap on an aisle, remembered for the item. */
export function MoveSheet({ item, onClose }: { item: ShoppingItem; onClose: () => void }) {
  const { t, i18n } = useTranslation('shopping');
  const { toast } = useToast();
  const aisles = useAisles(true);
  const move = useMoveItem();
  const name = itemName(item, i18n.language);

  const choose = (aisle: string) =>
    move.mutate(
      { key: item.key, aisle },
      {
        onSuccess: () => {
          onClose();
          toast({ title: t('move.done', { name, aisle: t(`aisles.${aisle}`) }), tone: 'success' });
        },
        onError: (error) => toast({ title: shoppingErrorText(t, error), tone: 'danger' }),
      },
    );

  return (
    <Sheet open onOpenChange={(open) => !open && onClose()} title={t('move.title', { name })}>
      {aisles.data === undefined ? (
        <Skeleton className="h-24 w-full rounded-2xl" />
      ) : (
        <div role="group" aria-label={t('move.label')} className="flex flex-wrap gap-2">
          {aisles.data.map((aisle) => (
            <ChipButton
              key={aisle}
              selected={aisle === item.aisle}
              disabled={move.isPending}
              onClick={() => (aisle === item.aisle ? onClose() : choose(aisle))}
            >
              {t(`aisles.${aisle}`, { defaultValue: aisle })}
            </ChipButton>
          ))}
        </div>
      )}
    </Sheet>
  );
}
