import { Plus, ScanBarcode } from 'lucide-react';
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Button, Input, Sheet, useToast } from '../../components/ui';
import { ApiError } from '../../lib/api';
import { useDebouncedValue } from '../../lib/useDebouncedValue';
import { useAddByBarcode, useBarcodeLookup } from '../barcode/api';
import { BarcodeScanner } from '../barcode/BarcodeScanner';
import { useAddProduct, useCatalogSearch } from './api';
import { catalogUnits, parseAmount, productName, saveErrorMessage, TEXT_UNITS } from './format';
import { QuantityField, type QuantityValue } from './QuantityField';
import type { AddProductInput, CatalogEntry, PantryItem, QuantityUnit } from './types';

const SEARCH_DEBOUNCE_MS = 200;

/** What is being added: a catalog entry or the typed text. */
type Choice = { entry: CatalogEntry } | { text: string };

/** A code read by the barcode reader (T32) and what the server said about it. */
interface ReadCode {
  code: string;
  status: 'looking' | 'found' | 'unknown' | 'unavailable' | 'invalid';
  name?: string;
}

function formatAmount(amount: number, language: string): string {
  return new Intl.NumberFormat(language, { maximumFractionDigits: 1, useGrouping: false }).format(amount);
}

function isInvalidCode(error: unknown): boolean {
  if (!(error instanceof ApiError)) return false;
  return (error.body as { detail?: { code?: unknown } } | null)?.detail?.code === 'invalid_barcode';
}

/**
 * "Aggiungi" (§4.8): search the catalog or keep the typed text, then an optional
 * quantity (pieces, weight, packs) and an optional expiry date. One button adds it.
 *
 * Or "Codice a barre" (§4.11, T32): the code read is looked up by the server (cache,
 * Open Food Facts); a known product is chosen with its package as the quantity, ready
 * to confirm with one tap. An unknown code or a network error leaves the search open
 * with a message: the product is added by hand and the code stays associated with it.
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
  const addByBarcode = useAddByBarcode();
  const lookup = useBarcodeLookup();
  const [scanning, setScanning] = useState(false);
  const [read, setRead] = useState<ReadCode | null>(null);
  const lookupId = useRef(0);

  const reset = () => {
    setText('');
    setChoice(null);
    setQuantity({ text: '', unit: 'piece' });
    setExpiry('');
    setScanning(false);
    setRead(null);
    lookupId.current += 1;
  };
  const choose = (next: Choice) => {
    setChoice(next);
    setQuantity({ text: '', unit: 'entry' in next ? next.entry.default_unit : 'piece' });
  };

  const onCode = (code: string) => {
    const id = (lookupId.current += 1);
    setScanning(false);
    setChoice(null);
    setRead({ code, status: 'looking' });
    lookup(code).then(
      (found) => {
        if (id !== lookupId.current) return;
        if (found.status !== 'found' || found.name === null) {
          setRead({ code, status: 'unknown' });
          return;
        }
        setRead({ code, status: 'found', name: found.name });
        const entry = found.ingredient;
        setChoice(entry ? { entry } : { text: found.name });
        const unit = found.quantity?.unit ?? (entry ? entry.default_unit : 'piece');
        setQuantity({ text: found.quantity ? formatAmount(found.quantity.amount, i18n.language) : '', unit });
      },
      (error: unknown) => {
        if (id !== lookupId.current) return;
        setRead({ code, status: isInvalidCode(error) ? 'invalid' : 'unavailable' });
      },
    );
  };

  const baseUnits: readonly QuantityUnit[] =
    choice === null ? [] : 'entry' in choice ? catalogUnits(choice.entry) : TEXT_UNITS;
  // The package read may be in a unit the product converts (125 g of a product counted in pieces).
  const units = baseUnits.includes(quantity.unit) || choice === null ? baseUnits : [...baseUnits, quantity.unit];
  const amount = parseAmount(quantity.text);
  const chosenName =
    choice === null ? '' : 'entry' in choice ? productName(choice.entry, i18n.language) : choice.text;

  const submit = () => {
    if (choice === null) return;
    const body: AddProductInput = 'entry' in choice ? { ingredient_id: choice.entry.id } : { label: choice.text };
    if (amount !== null) body.quantity = { amount, unit: quantity.unit };
    if (expiry) body.expires_on = expiry;
    const options = {
      onSuccess: (item: PantryItem | null) => {
        if (item === null) return;
        toast({ title: t('done.added', { name: productName(item, i18n.language) }), tone: 'success' });
        setOpen(false);
        reset();
        onAdded(item);
      },
      onError: (error: unknown) => toast({ title: saveErrorMessage(error, t), tone: 'danger' }),
    };
    if (read !== null && read.status !== 'invalid' && read.status !== 'looking') {
      addByBarcode.mutate({ code: read.code, body }, options);
    } else {
      add.mutate(body, options);
    }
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
          <Button loading={add.isPending || addByBarcode.isPending} onClick={submit}>
            {t('addSheet.submit')}
          </Button>
        )
      }
    >
      {scanning ? (
        <BarcodeScanner onCode={onCode} onCancel={() => setScanning(false)} />
      ) : choice === null ? (
        <div className="flex flex-col gap-3">
          {read !== null && read.status !== 'found' && (
            <p
              role="status"
              className={
                read.status === 'looking'
                  ? 'text-sm text-muted-foreground'
                  : 'rounded-xl bg-warning-soft p-3 text-sm text-foreground'
              }
            >
              {t(`barcode:${read.status}`, { code: read.code })}
            </p>
          )}
          <Input
            type="search"
            label={t('addSheet.search')}
            autoComplete="off"
            value={text}
            onChange={(event) => setText(event.target.value)}
          />
          {!typed && (
            <Button variant="secondary" className="justify-start" onClick={() => setScanning(true)}>
              <ScanBarcode aria-hidden />
              {t('barcode:scan')}
            </Button>
          )}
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
          {read?.status === 'found' && (
            <p className="-mt-2 text-sm text-muted-foreground" data-testid="barcode-read">
              {t('barcode:read', { name: read.name, code: read.code })}
            </p>
          )}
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
