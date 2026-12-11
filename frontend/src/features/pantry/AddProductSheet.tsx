import { Plus } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Button, Input, Sheet, useToast } from '../../components/ui';
import { useDebouncedValue } from '../../lib/useDebouncedValue';
import { useAddProduct, useCatalogSearch } from './api';
import { catalogUnits, parseAmount, productName, saveErrorMessage, TEXT_UNITS } from './format';
import { QuantityField, type QuantityValue } from './QuantityField';
import type { AddProductInput, CatalogEntry, PantryItem } from './types';

const SEARCH_DEBOUNCE_MS = 200;

/** What is being added: a catalog entry or the typed text. */
type Choice = { entry: CatalogEntry } | { text: string };

/**
 * "Aggiungi" (§4.8): search the catalog or keep the typed text, then an optional
 * quantity (pieces, weight, packs) and an optional expiry date. One button adds it.
 */
export function AddProductSheet({ onAdded }: { onAdded: (item: PantryItem) => void }) {
  const { t, i18n } = useTranslation('pantry');
  const { toast } = useToast();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState('');
  const [choice, setChoice] = useState<Choice | null>(null);
  const [quantity, setQuantity] = useState<QuantityValue>({ text: '', unit: 'piece' });
  const [expiry, setExpiry] = useState('');
  const query = useDebouncedValue(text, SEARCH_DEBOUNCE_MS);
  const results = useCatalogSearch(choice ? '' : query);
  const add = useAddProduct();

  const reset = () => {
    setText('');
    setChoice(null);
    setQuantity({ text: '', unit: 'piece' });
    setExpiry('');
  };
  const choose = (next: Choice) => {
    setChoice(next);
    setQuantity({ text: '', unit: 'entry' in next ? next.entry.default_unit : 'piece' });
  };

  const units = choice === null ? [] : 'entry' in choice ? catalogUnits(choice.entry) : TEXT_UNITS;
  const amount = parseAmount(quantity.text);
  const chosenName =
    choice === null ? '' : 'entry' in choice ? productName(choice.entry, i18n.language) : choice.text;

  const submit = () => {
    if (choice === null) return;
    const body: AddProductInput = 'entry' in choice ? { ingredient_id: choice.entry.id } : { label: choice.text };
    if (amount !== null) body.quantity = { amount, unit: quantity.unit };
    if (expiry) body.expires_on = expiry;
    add.mutate(body, {
      onSuccess: (item) => {
        if (item === null) return;
        toast({ title: t('done.added', { name: productName(item, i18n.language) }), tone: 'success' });
        setOpen(false);
        reset();
        onAdded(item);
      },
      onError: (error) => toast({ title: saveErrorMessage(error, t), tone: 'danger' }),
    });
  };

  const typed = text.trim();
  const items = typed && results.data ? results.data : [];

  return (
    <Sheet
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        if (!next) reset();
      }}
      title={t('addSheet.title')}
      trigger={
        <Button>
          <Plus aria-hidden />
          {t('add')}
        </Button>
      }
      footer={
        choice !== null && (
          <Button loading={add.isPending} onClick={submit}>
            {t('addSheet.submit')}
          </Button>
        )
      }
    >
      {choice === null ? (
        <div className="flex flex-col gap-3">
          <Input
            type="search"
            label={t('addSheet.search')}
            autoComplete="off"
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
          {items.length > 0 && (
            <ul aria-label={t('addSheet.results')} className="flex flex-col gap-1">
              {items.map((entry) => (
                <li key={entry.id}>
                  <Button variant="ghost" className="w-full justify-start" onClick={() => choose({ entry })}>
                    {productName(entry, i18n.language)}
                  </Button>
                </li>
              ))}
            </ul>
          )}
          {typed && results.isSuccess && items.length === 0 && (
            <p className="text-sm text-muted-foreground">{t('addSheet.noResults')}</p>
          )}
          {typed && (
            <Button variant="secondary" className="justify-start" onClick={() => choose({ text: typed })}>
              <Plus aria-hidden />
              {t('addSheet.asText', { text: typed })}
            </Button>
          )}
        </div>
      ) : (
        <div className="flex flex-col gap-4">
          <div className="flex items-center justify-between gap-2">
            <p className="text-lg font-semibold" data-testid="pantry-add-choice">
              {chosenName}
            </p>
            <Button variant="ghost" onClick={() => setChoice(null)}>
              {t('addSheet.change')}
            </Button>
          </div>
          <QuantityField label={t('addSheet.quantity')} value={quantity} units={units} onChange={setQuantity} />
          <Input
            type="date"
            label={t('addSheet.expiry')}
            value={expiry}
            onChange={(event) => setExpiry(event.target.value)}
          />
        </div>
      )}
    </Sheet>
  );
}
