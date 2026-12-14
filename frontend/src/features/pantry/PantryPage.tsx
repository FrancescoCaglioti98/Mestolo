import { CalendarClock } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  Button,
  Card,
  CardBody,
  CardDescription,
  CardTitle,
  Chip,
  ChipButton,
  PageHeader,
  Skeleton,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  useToast,
} from '../../components/ui';
import { formatQuantity } from '../../lib/quantity';
import { localToday } from '../../lib/today';
import { useCloseProposal, useConfirmStock, usePantry } from './api';
import { AddProductSheet } from './AddProductSheet';
import { formatShortDay, isExpired, productName, saveErrorMessage, stateChip } from './format';
import { ProductSheet } from './ProductSheet';
import { PANTRY_TABS, type PantryData, type PantryItem, type PantryTab } from './types';

function ExpiryChip({ item }: { item: PantryItem }) {
  const { t, i18n } = useTranslation('pantry');
  if (item.expires_on === null) return null;
  const day = formatShortDay(item.expires_on, i18n.language);
  const expired = isExpired(item, localToday());
  return (
    <Chip tone={expired ? 'danger' : item.expiring_soon ? 'warning' : 'neutral'} icon={<CalendarClock aria-hidden />}>
      {t(expired ? 'expired' : 'expires', { day })}
    </Chip>
  );
}

/** One product: name, state chip, expiry; staples and long-life products also show the bar. */
function ProductRow({ item, onOpen }: { item: PantryItem; onOpen: () => void }) {
  const { t, i18n } = useTranslation('pantry');
  const chip = stateChip(item);
  const withBar = item.tab !== 'fresh';
  return (
    <li>
      <Card asChild>
        <button
          type="button"
          onClick={onOpen}
          className="flex min-h-touch w-full flex-col gap-2 px-4 py-3 text-left"
        >
          <span className="flex w-full flex-wrap items-center gap-2">
            <span className="min-w-0 flex-1 truncate font-semibold">{productName(item, i18n.language)}</span>
            <ExpiryChip item={item} />
            <Chip tone={chip.tone}>{t(`state.${chip.key}`)}</Chip>
          </span>
          {withBar && item.shown !== null && (
            <span className="flex w-full items-center gap-3 text-sm text-muted-foreground">
              {item.level !== null && (
                <span aria-hidden className="h-2 flex-1 overflow-hidden rounded-full bg-muted">
                  <span className="block h-full rounded-full bg-primary" style={{ width: `${item.level * 100}%` }} />
                </span>
              )}
              <span>{t('about', { quantity: formatQuantity(t, item.shown, i18n.language) })}</span>
            </span>
          )}
        </button>
      </Card>
    </li>
  );
}

function ProductList({ tab, items, onOpen }: { tab: PantryTab; items: PantryItem[]; onOpen: (key: string) => void }) {
  const { t } = useTranslation('pantry');
  if (items.length === 0) return <p className="px-1 text-sm text-muted-foreground">{t(`empty.${tab}`)}</p>;
  return (
    <ul aria-label={t('list.label', { tab: t(`tabs.${tab}`) })} className="flex flex-col gap-2">
      {items.map((item) => (
        <ProductRow key={item.item_key} item={item} onOpen={() => onOpen(item.item_key)} />
      ))}
    </ul>
  );
}

/** "Al primo uso": the typical staples, one tap each, optional (§4.8). */
function StockProposal({ proposal }: { proposal: PantryData['stock_proposal'] }) {
  const { t, i18n } = useTranslation('pantry');
  const { toast } = useToast();
  const confirm = useConfirmStock();
  const close = useCloseProposal();
  if (!proposal.open) return null;
  const onError = (error: unknown) => toast({ title: saveErrorMessage(error, t), tone: 'danger' });
  return (
    <Card className="mt-6">
      <CardBody className="flex flex-col gap-3">
        <div>
          <CardTitle level={2}>{t('proposal.title')}</CardTitle>
          <CardDescription>{t('proposal.description')}</CardDescription>
        </div>
        <div role="group" aria-label={t('proposal.label')} className="flex flex-wrap gap-2">
          {proposal.items.map((entry) => (
            <ChipButton
              key={entry.ingredient_id}
              disabled={confirm.isPending}
              onClick={() =>
                confirm.mutate(entry.ingredient_id, {
                  onSuccess: () =>
                    toast({ title: t('done.stock', { name: productName(entry, i18n.language) }), tone: 'success' }),
                  onError,
                })
              }
            >
              {productName(entry, i18n.language)}
            </ChipButton>
          ))}
        </div>
        <div>
          <Button variant="secondary" loading={close.isPending} onClick={() => close.mutate(undefined, { onError })}>
            {t('proposal.close')}
          </Button>
        </div>
      </CardBody>
    </Card>
  );
}

/**
 * `/pantry` (PIANO.md §4.8): three short tabs (fresh, staples, other long-life), a tap on
 * a product opens its sheet with one-tap answers, "Aggiungi" on top, the typical staples
 * proposed at first use. No question is required: the estimate works on its own.
 */
export function PantryPage() {
  const { t } = useTranslation('pantry');
  const pantry = usePantry();
  const [tab, setTab] = useState<PantryTab>('fresh');
  const [openKey, setOpenKey] = useState<string | null>(null);
  const data = pantry.data;
  const opened = data && openKey ? PANTRY_TABS.flatMap((key) => data[key]).find((i) => i.item_key === openKey) : undefined;
  const updating = pantry.isFetching && !pantry.isLoading;

  let content;
  if (data === undefined) {
    content = pantry.isError ? (
      <div role="alert" className="flex flex-col items-start gap-3 rounded-2xl bg-danger-soft p-4 text-sm">
        <p className="text-danger">{t('loadError')}</p>
        <Button variant="secondary" onClick={() => void pantry.refetch()}>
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
    content = (
      <>
        <Tabs value={tab} onValueChange={(value) => setTab(value as PantryTab)}>
          <TabsList aria-label={t('tabs.label')} className="w-full">
            {PANTRY_TABS.map((key) => (
              <TabsTrigger key={key} value={key} className="flex-1 whitespace-normal px-2 py-1 text-center leading-tight">
                {t(`tabs.${key}`)}
                <span className="text-xs text-muted-foreground">{data[key].length}</span>
              </TabsTrigger>
            ))}
          </TabsList>
          {PANTRY_TABS.map((key) => (
            <TabsContent key={key} value={key}>
              <ProductList tab={key} items={data[key]} onOpen={setOpenKey} />
            </TabsContent>
          ))}
        </Tabs>
        <StockProposal proposal={data.stock_proposal} />
      </>
    );
  }

  return (
    <>
      <PageHeader
        title={t('title')}
        actions={<AddProductSheet onAdded={(item) => setTab(item.tab)} />}
        className="mb-4"
      />
      {/* Always present, so the page does not jump while the data are refreshed (Lezioni §5). */}
      <p role="status" className="mb-2 min-h-5 text-sm text-muted-foreground">
        {updating ? t('updating') : null}
      </p>
      {content}
      {opened && <ProductSheet key={opened.item_key} item={opened} onClose={() => setOpenKey(null)} />}
    </>
  );
}
