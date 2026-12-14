import { useTranslation } from 'react-i18next';

import { ChipButton, Skeleton } from '../../components/ui';
import { useBringLists } from './api';
import { bringErrorText, chosenList } from './format';

/**
 * The Bring! list of the settings menu (PIANO.md §4.12, §5.1): one tap on a list of the
 * account. Nothing chosen and a single list: that one is used (and shown as chosen).
 */
export function BringListChoice({
  saved,
  label,
  onChoose,
}: {
  saved: string | null;
  label: string;
  onChoose: (id: string) => void;
}) {
  const { t } = useTranslation(['bring', 'common']);
  const lists = useBringLists(true);
  if (lists.data === undefined) {
    if (lists.isError) {
      return (
        <p role="alert" className="text-sm text-danger">
          {bringErrorText(t, lists.error)}
        </p>
      );
    }
    return (
      <div aria-busy="true">
        <span className="sr-only">{t('common:loading')}</span>
        <Skeleton className="h-11 w-full" />
      </div>
    );
  }
  if (lists.data.length === 0) {
    return <p className="text-sm text-muted-foreground">{t('bring:errors.bring_no_lists')}</p>;
  }
  const chosen = chosenList(lists.data, saved);
  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-2">
      {lists.data.map((list) => (
        <ChipButton
          key={list.id}
          selected={chosen?.id === list.id}
          onClick={() => {
            if (saved !== list.id) onChoose(list.id);
          }}
        >
          {list.name}
        </ChipButton>
      ))}
    </div>
  );
}
