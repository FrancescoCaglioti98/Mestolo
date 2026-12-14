import { ThumbsDown, ThumbsUp, X } from 'lucide-react';
import { useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';

import { Button, Card, ChipButton, useToast } from '../../components/ui';
import { cn } from '../../lib/cn';
import { localToday } from '../../lib/today';
import { useDismissCard, useFreshFinished, useVerdict } from './api';
import { DetailsSheet } from './DetailsSheet';
import { chipName, errorKey, weekday, whenKey } from './format';
import type { FreshChip, MealCard, Verdict } from './types';

/**
 * The card of a meal just done (PIANO.md §4.9): "Com'era …? 👍 👎" and the fresh products
 * as chips to tap when finished. Every answer is one tap and optional; the ✕ closes the
 * card without asking anything. After the verdict "Dettagli" opens the optional details.
 * The same component is the final card of the cooking mode (T52).
 */
export function MealCardView({ card, onClosed }: { card: MealCard; onClosed?: () => void }) {
  const { t, i18n } = useTranslation('cards');
  const { toast } = useToast();
  const verdict = useVerdict(card.slot_id);
  const fresh = useFreshFinished(card.slot_id);
  const dismiss = useDismissCard(card.slot_id);
  const [details, setDetails] = useState(false);
  const title = card.recipe.title;
  const onError = (error: unknown) => toast({ title: t(errorKey(error)), tone: 'danger' });

  const answer = (value: Verdict) => verdict.mutate(value, { onError });

  const toggle = (chip: FreshChip, finished: boolean) => {
    const name = chipName(chip, i18n.language);
    fresh.mutate(
      { key: chip.item_key, finished },
      {
        onSuccess: () =>
          toast({
            title: t(finished ? 'fresh.finished' : 'fresh.undone', { name }),
            tone: 'success',
            action: finished
              ? {
                  label: t('undo'),
                  onClick: () => fresh.mutate({ key: chip.item_key, finished: false }, { onError }),
                }
              : undefined,
          }),
        onError,
      },
    );
  };

  const close = () => dismiss.mutate(undefined, { onSuccess: onClosed, onError });

  const when = t(whenKey(card, localToday()), {
    day: weekday(card.date, i18n.language),
  });

  return (
    <Card role="group" aria-label={t('label', { title })} data-card={card.slot_id} className="p-4">
      <div className="flex items-start gap-2">
        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
          <p className="text-sm text-muted-foreground">{when}</p>
          <h3 className="text-lg font-semibold leading-snug">{t('question', { title })}</h3>
        </div>
        <Button
          variant="ghost"
          size="icon"
          aria-label={t('dismiss', { title })}
          loading={dismiss.isPending}
          onClick={close}
          className="-mr-2 -mt-2"
        >
          <X aria-hidden />
        </Button>
      </div>

      <div role="group" aria-label={t('verdict.label')} className="mt-3 flex flex-wrap gap-2">
        <VerdictButton
          selected={card.verdict === 'liked'}
          disabled={verdict.isPending}
          onClick={() => answer('liked')}
          icon={<ThumbsUp aria-hidden />}
          label={t('verdict.liked')}
        />
        <VerdictButton
          selected={card.verdict === 'disliked'}
          disabled={verdict.isPending}
          onClick={() => answer('disliked')}
          icon={<ThumbsDown aria-hidden />}
          label={t('verdict.disliked')}
        />
        {card.verdict !== null && (
          <Button variant="ghost" onClick={() => setDetails(true)}>
            {t('details.open')}
          </Button>
        )}
      </div>

      {card.fresh.length > 0 && (
        <div className="mt-3 flex flex-col gap-2">
          <p id={`card-fresh-${card.slot_id}`} className="text-sm text-muted-foreground">
            {t('fresh.label')}
          </p>
          <div role="group" aria-labelledby={`card-fresh-${card.slot_id}`} className="flex flex-wrap gap-2">
            {card.fresh.map((chip) => (
              <ChipButton
                key={chip.item_key}
                selected={chip.finished}
                disabled={fresh.isPending}
                onClick={() => toggle(chip, !chip.finished)}
              >
                {chipName(chip, i18n.language)}
              </ChipButton>
            ))}
          </div>
        </div>
      )}

      {details && <DetailsSheet card={card} onClose={() => setDetails(false)} />}
    </Card>
  );
}

function VerdictButton({
  selected,
  disabled,
  onClick,
  icon,
  label,
}: {
  selected: boolean;
  disabled: boolean;
  onClick: () => void;
  icon: ReactNode;
  label: string;
}) {
  return (
    <Button
      variant="secondary"
      aria-pressed={selected}
      disabled={disabled}
      onClick={onClick}
      className={cn(selected && 'border-primary bg-accent text-accent-foreground')}
    >
      {icon}
      {label}
    </Button>
  );
}
