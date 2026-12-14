import { Star } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

import { Button, ChipButton, Sheet, Textarea, useToast } from '../../components/ui';
import { useCardDetails } from './api';
import { errorKey } from './format';
import type { CardDetails, Effort, MealCard } from './types';

const STARS = [1, 2, 3, 4, 5] as const;
const EFFORTS: readonly Effort[] = ['easy', 'right', 'too_complex'];

/**
 * The optional details of a rating (PIANO.md §4.9): stars, effort, "da rifare", notes.
 * Opened only from "Dettagli" after the verdict; nothing here is required.
 */
export function DetailsSheet({ card, onClose }: { card: MealCard; onClose: () => void }) {
  const { t } = useTranslation('cards');
  const { toast } = useToast();
  const save = useCardDetails(card.slot_id);
  const [values, setValues] = useState<CardDetails>(card.details);
  const set = (changes: Partial<CardDetails>) => setValues((current) => ({ ...current, ...changes }));

  const submit = () =>
    save.mutate(
      { ...values, notes: values.notes?.trim() ? values.notes : null },
      {
        onSuccess: () => {
          toast({ title: t('details.saved'), tone: 'success' });
          onClose();
        },
        onError: (error) => toast({ title: t(errorKey(error)), tone: 'danger' }),
      },
    );

  return (
    <Sheet
      open
      onOpenChange={(open) => !open && onClose()}
      title={t('details.title', { title: card.recipe.title })}
      description={t('details.description')}
      footer={
        <Button className="w-full" loading={save.isPending} onClick={submit}>
          {t('details.save')}
        </Button>
      }
    >
      <div className="flex flex-col gap-5">
        <div role="group" aria-label={t('details.stars')} className="flex flex-col gap-2">
          <p className="text-sm font-medium">{t('details.stars')}</p>
          <div className="flex gap-1">
            {STARS.map((count) => {
              const filled = values.stars !== null && count <= values.stars;
              return (
                <Button
                  key={count}
                  variant="ghost"
                  size="icon"
                  aria-label={t('details.star', { count })}
                  aria-pressed={values.stars === count}
                  onClick={() => set({ stars: values.stars === count ? null : count })}
                >
                  <Star aria-hidden className={filled ? 'fill-primary text-primary' : 'text-muted-foreground'} />
                </Button>
              );
            })}
          </div>
        </div>

        <div role="group" aria-label={t('details.effort')} className="flex flex-col gap-2">
          <p className="text-sm font-medium">{t('details.effort')}</p>
          <div className="flex flex-wrap gap-2">
            {EFFORTS.map((effort) => (
              <ChipButton
                key={effort}
                selected={values.effort === effort}
                onClick={() => set({ effort: values.effort === effort ? null : effort })}
              >
                {t(`details.effortOptions.${effort}`)}
              </ChipButton>
            ))}
          </div>
        </div>

        <div>
          <ChipButton
            selected={values.make_again === true}
            onClick={() => set({ make_again: values.make_again === true ? null : true })}
          >
            {t('details.makeAgain')}
          </ChipButton>
        </div>

        <Textarea
          label={t('details.notes')}
          rows={3}
          maxLength={1000}
          value={values.notes ?? ''}
          onChange={(event) => set({ notes: event.target.value })}
        />
      </div>
    </Sheet>
  );
}
