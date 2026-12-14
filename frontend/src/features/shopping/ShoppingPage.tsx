import { ChevronDown, Circle, CircleCheck, Pencil, Plus, ShoppingBasket, WifiOff } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';

import { Button, Card, CardBody, EmptyState, Input, PageHeader, Skeleton, useToast } from '../../components/ui';
import { ApiError } from '../../lib/api';
import { cn } from '../../lib/cn';
import { useOnline } from '../../lib/online';
import { SendToBring } from '../bring/SendToBring';
import {
  useAddManual,
  useAnswerCheck,
  useRemoveManual,
  useShoppingList,
  useTick,
  useUndoTick,
} from './api';
import { AislesSheet } from './AislesSheet';
import { BulkPurchaseSheet } from './BulkPurchaseSheet';
import { itemName, itemsToBuy, quantitiesText, shoppingErrorText, mealUseText } from './format';
import { MoveSheet } from './MoveSheet';
import { PurchaseSheet } from './PurchaseSheet';
import type { ShoppingItem, ShoppingList } from './types';

type ErrorToast = (error: unknown) => void;

function useErrorToast(): ErrorToast {
  const { t } = useTranslation('shopping');
  const { toast } = useToast();
  return (error) => toast({ title: shoppingErrorText(t, error), tone: 'danger' });
}

/** "Aggiungi" on top, always available (§4.6): the text goes through the parser on the server. */
function AddItemForm() {
  const { t, i18n } = useTranslation('shopping');
  const { toast } = useToast();
  const onError = useErrorToast();
  const add = useAddManual();
  const [text, setText] = useState('');

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const label = text.trim();
    if (!label) return;
    add.mutate(label, {
      onSuccess: () => {
        setText('');
        toast({ title: t('add.done', { name: itemName({ label, name_en: null }, i18n.language) }), tone: 'success' });
      },
      onError,
    });
  };

  return (
    <form onSubmit={submit} className="mb-4 flex items-end gap-2">
      <Input
        label={t('add.label')}
        hideLabel
        placeholder={t('add.placeholder')}
        className="flex-1"
        value={text}
        maxLength={80}
        onChange={(event) => setText(event.target.value)}
      />
      <Button type="submit" variant="secondary" size="icon" aria-label={t('add.submit')} loading={add.isPending}>
        <Plus aria-hidden />
      </Button>
    </form>
  );
}

/** "A cosa serve" (§4.6): shown only after a tap on the item, with the actions on it. */
function ItemDetails({ item, actions }: { item: ShoppingItem; actions: RowActions }) {
  const { t, i18n } = useTranslation('shopping');
  return (
    <div className="flex flex-col gap-2 pb-3 pl-14 pr-2 text-sm">
      <p className="font-medium text-muted-foreground">{t('uses.title')}</p>
      <ul className="flex flex-col gap-1">
        {item.uses.map((use) => (
          <li key={use.slot_id}>{mealUseText(t, use, i18n.language)}</li>
        ))}
        {item.manual_ids.length > 0 && <li>{t('uses.manual')}</li>}
        {item.uses.length === 0 && item.manual_ids.length === 0 && <li>{t('uses.stock')}</li>}
      </ul>
      <div className="flex flex-wrap gap-2">
        <Button variant="secondary" onClick={() => actions.move(item)}>
          {t('move.action')}
        </Button>
        {item.manual_ids.length > 0 && item.uses.length === 0 && (
          <Button variant="ghost" loading={actions.pending === item.key} onClick={() => actions.removeManual(item)}>
            {t('removeManual')}
          </Button>
        )}
      </div>
    </div>
  );
}

/**
 * What a row can do. The mutations live in the list, which stays mounted: a row leaves
 * the screen as soon as the new list arrives (ticked → "Nel carrello"), and the toasts of
 * its actions must still appear.
 */
interface RowActions {
  tick: (item: ShoppingItem) => void;
  removeManual: (item: ShoppingItem) => void;
  move: (item: ShoppingItem) => void;
  /** The key of the item whose action is running, if any. */
  pending: string | null;
}

function useRowActions(onMove: (item: ShoppingItem) => void): RowActions {
  const { t, i18n } = useTranslation('shopping');
  const { toast } = useToast();
  const onError = useErrorToast();
  const tick = useTick();
  const undo = useUndoTick();
  const remove = useRemoveManual();
  const [removing, setRemoving] = useState<string | null>(null);
  const pending = tick.isPending ? (tick.variables?.key ?? null) : remove.isPending ? removing : null;
  return {
    pending,
    move: onMove,
    tick: (item) => {
      const name = itemName(item, i18n.language);
      tick.mutate(
        { key: item.key },
        {
          onSuccess: (list) => {
            const cartId = list.cart.find((i) => i.key === item.key)?.purchase?.cart_id;
            toast({
              title: t('tick.done', { name }),
              tone: 'success',
              action:
                cartId === undefined
                  ? undefined
                  : { label: t('cart.undo'), onClick: () => undo.mutate(cartId, { onError }) },
            });
          },
          onError,
        },
      );
    },
    removeManual: (item) => {
      const name = itemName(item, i18n.language);
      setRemoving(item.key);
      // One manual item at a time: an item with two is still to buy after the first.
      remove.mutate(item.manual_ids[0]!, {
        onSuccess: () => toast({ title: t('removed', { name }), tone: 'success' }),
        onError,
      });
    },
  };
}

/** An item to buy: one tap on the circle ticks it, a tap on the name shows what it is for. */
function BuyRow({ item, actions }: { item: ShoppingItem; actions: RowActions }) {
  const { t, i18n } = useTranslation('shopping');
  const [open, setOpen] = useState(false);
  const name = itemName(item, i18n.language);
  const quantity = quantitiesText(t, item.quantity, i18n.language);

  return (
    <li data-item={item.key} className="border-b border-border last:border-b-0">
      <div className="flex items-center gap-1">
        <Button
          variant="ghost"
          size="icon"
          aria-label={t('tick.action', { name })}
          loading={actions.pending === item.key}
          onClick={() => actions.tick(item)}
          className="text-muted-foreground"
        >
          <Circle aria-hidden />
        </Button>
        <button
          type="button"
          aria-expanded={open}
          aria-label={t('item.details', { name })}
          onClick={() => setOpen((value) => !value)}
          onContextMenu={(event) => {
            event.preventDefault(); // long press on Android Chrome, right click on a computer
            actions.move(item);
          }}
          className="flex min-h-touch min-w-0 flex-1 items-center gap-2 pr-2 text-left"
        >
          <span className="min-w-0 flex-1 truncate">{name}</span>
          {quantity && <span className="shrink-0 text-sm text-muted-foreground">{quantity}</span>}
          <ChevronDown aria-hidden className={cn('size-4 shrink-0 text-muted-foreground', open && 'rotate-180')} />
        </button>
      </div>
      {open && <ItemDetails item={item} actions={actions} />}
    </li>
  );
}

/** "Controlla prima di uscire" (§4.7): on top, one tap per item, ignorable (unanswered = bought). */
function CheckSection({ items }: { items: ShoppingItem[] }) {
  const { t, i18n } = useTranslation('shopping');
  const onError = useErrorToast();
  const answer = useAnswerCheck();
  if (items.length === 0) return null;
  return (
    <Card className="mb-4 border-warning/40">
      <CardBody className="flex flex-col gap-2">
        <div className="flex flex-wrap items-baseline justify-between gap-x-3">
          <h2 className="font-semibold">{t('check.title')}</h2>
          <p className="text-sm text-muted-foreground">{t('check.hint')}</p>
        </div>
        <ul aria-label={t('check.label')} className="flex flex-col">
          {items.map((item) => {
            const name = itemName(item, i18n.language);
            const needed = quantitiesText(t, item.needed, i18n.language);
            const pending = answer.isPending && answer.variables?.key === item.key;
            return (
              <li
                key={item.key}
                data-item={item.key}
                className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-border py-1.5 last:border-b-0"
              >
                <span className="flex min-w-0 flex-1 flex-col">
                  <span className="truncate font-medium">{name}</span>
                  {needed && (
                    <span className="truncate text-sm text-muted-foreground">{t('check.needed', { quantity: needed })}</span>
                  )}
                </span>
                <span role="group" aria-label={t('check.answers', { name })} className="flex gap-2">
                  <Button
                    variant="secondary"
                    className="px-3"
                    disabled={pending}
                    onClick={() => answer.mutate({ key: item.key, answer: 'have' }, { onError })}
                  >
                    {t('check.have')}
                  </Button>
                  <Button
                    variant="secondary"
                    className="px-3"
                    disabled={pending}
                    onClick={() => answer.mutate({ key: item.key, answer: 'to_buy' }, { onError })}
                  >
                    {t('check.toBuy')}
                  </Button>
                </span>
              </li>
            );
          })}
        </ul>
      </CardBody>
    </Card>
  );
}

/** "Nel carrello": ticked today, struck through at the end, with "annulla" and the arrow. */
function CartSection({ items, onEdit }: { items: ShoppingItem[]; onEdit: (item: ShoppingItem) => void }) {
  const { t, i18n } = useTranslation('shopping');
  const onError = useErrorToast();
  const undo = useUndoTick();
  if (items.length === 0) return null;
  return (
    <section className="mt-6">
      <h2 className="mb-2 px-1 text-sm font-semibold uppercase tracking-wide text-muted-foreground">
        {t('cart.title')}
      </h2>
      <ul aria-label={t('cart.label')} className="flex flex-col">
        {items.map((item) => {
          const name = itemName(item, i18n.language);
          const purchase = item.purchase;
          const shown = purchase?.shown ? quantitiesText(t, [purchase.shown], i18n.language) : '';
          return (
            <li key={item.key} data-item={item.key} className="flex items-center gap-1 border-b border-border last:border-b-0">
              <span className="flex size-11 shrink-0 items-center justify-center text-success [&_svg]:size-5">
                <CircleCheck aria-hidden />
              </span>
              <span className="min-w-0 flex-1 truncate text-muted-foreground line-through">{name}</span>
              {purchase?.tracked && (
                <Button
                  variant="ghost"
                  aria-label={t('cart.edit', { name })}
                  onClick={() => onEdit(item)}
                  className="text-sm text-muted-foreground"
                >
                  {shown || t('cart.noQuantity')}
                  <Pencil aria-hidden className="!size-4" />
                </Button>
              )}
              {purchase && (
                <Button
                  variant="ghost"
                  aria-label={t('cart.undoItem', { name })}
                  disabled={undo.isPending}
                  onClick={() => undo.mutate(purchase.cart_id, { onError })}
                >
                  {t('cart.undo')}
                </Button>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function ListContent({ list }: { list: ShoppingList }) {
  const { t } = useTranslation('shopping');
  const [moving, setMoving] = useState<ShoppingItem | null>(null);
  const [editing, setEditing] = useState<ShoppingItem | null>(null);
  const actions = useRowActions(setMoving);
  const empty = list.check.length === 0 && list.aisles.length === 0;
  return (
    <>
      <CheckSection items={list.check} />
      {empty ? (
        list.cart.length === 0 && (
          <EmptyState icon={<ShoppingBasket aria-hidden />} title={t('empty.title')} description={t('empty.description')} />
        )
      ) : (
        <div className="flex flex-col gap-4">
          {list.aisles.map((group) => {
            const aisle = t(`aisles.${group.aisle}`, { defaultValue: group.aisle });
            return (
              <section key={group.aisle} data-aisle={group.aisle}>
                <h2 className="mb-1 px-1 text-sm font-semibold uppercase tracking-wide text-muted-foreground">
                  {aisle}
                </h2>
                <Card>
                  <ul aria-label={t('toBuy.label', { aisle })}>
                    {group.items.map((item) => (
                      <BuyRow key={item.key} item={item} actions={actions} />
                    ))}
                  </ul>
                </Card>
              </section>
            );
          })}
        </div>
      )}
      <CartSection items={list.cart} onEdit={setEditing} />
      {moving && <MoveSheet key={moving.key} item={moving} onClose={() => setMoving(null)} />}
      {editing && <PurchaseSheet key={editing.key} item={editing} onClose={() => setEditing(null)} />}
    </>
  );
}

/** §4.13: no offline mode; the last list stays readable and this says why nothing can change. */
function OfflineBanner() {
  const { t } = useTranslation('shopping');
  return (
    <p
      role="status"
      className="mb-3 flex items-center gap-2 rounded-2xl bg-warning-soft px-3 py-2 text-sm text-warning [&_svg]:size-4 [&_svg]:shrink-0"
    >
      <WifiOff aria-hidden />
      {t('offline')}
    </p>
  );
}

/**
 * `/shopping` (PIANO.md §4.6, §4.7, D1): the list writes itself from the plan and the
 * pantry (no "genera" or "rigenera"). Short: "Ho fatto la spesa", "Reparti" and
 * "Aggiungi" on top, "Controlla prima di uscire" right under them, then the items by
 * aisle (one tap ticks them) and "Nel carrello" at the end.
 */
export function ShoppingPage() {
  const { t } = useTranslation('shopping');
  const shopping = useShoppingList();
  const list = shopping.data;
  const updating = shopping.isFetching && !shopping.isLoading;
  const toBuy = list ? itemsToBuy(list) : [];
  // §4.13: offline for the browser, or the server no longer reachable (a fetch that
  // failed without an HTTP answer) while the last list is still shown. Every change is
  // disabled (the fieldsets below) until the network comes back: no queue of changes.
  const online = useOnline();
  const unreachable = list !== undefined && shopping.isError && !(shopping.error instanceof ApiError);
  const readOnly = !online || unreachable;

  let content;
  if (list === undefined) {
    content = shopping.isError ? (
      <div role="alert" className="flex flex-col items-start gap-3 rounded-2xl bg-danger-soft p-4 text-sm">
        <p className="text-danger">{t('loadError')}</p>
        <Button variant="secondary" onClick={() => void shopping.refetch()}>
          {t('retry')}
        </Button>
      </div>
    ) : (
      <div aria-busy="true" className="flex flex-col gap-3">
        <span className="sr-only">{t('common:loading')}</span>
        {[0, 1, 2].map((key) => (
          <Skeleton key={key} className="h-14 w-full rounded-2xl" />
        ))}
      </div>
    );
  } else {
    content = <ListContent list={list} />;
  }

  return (
    <>
      <PageHeader
        title={t('title')}
        actions={
          <fieldset disabled={readOnly} className="contents">
            {list?.bulk_purchase && <BulkPurchaseSheet items={toBuy} />}
            <AislesSheet />
          </fieldset>
        }
        className="mb-3"
      />
      {readOnly && <OfflineBanner />}
      <fieldset disabled={readOnly} className="min-w-0">
        <SendToBring items={toBuy} />
        <AddItemForm />
        {/* Always present, so the page does not jump while the data are refreshed (Lezioni §5). */}
        <p role="status" className="-mt-2 mb-1 min-h-5 text-sm text-muted-foreground">
          {updating ? t('updating') : null}
        </p>
        {content}
      </fieldset>
    </>
  );
}
