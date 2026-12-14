import { PartyPopper } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';

import { Button, Skeleton } from '../../components/ui';
import { MealCardView } from '../cards/MealCardView';
import type { CardRef } from '../cards/types';
import { useFinalCard } from './api';

function positiveInt(value: string | null): number | null {
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null;
}

/**
 * `/cook/:id/done`: the end of the cooking mode (PIANO.md §4.10). The meal is already
 * saved as cooked; here the **same card as the home's** (👍 👎 + fresh products finished),
 * all optional: "Chiudi" leaves without answering, nothing else is asked.
 *
 * `?slot=ID` (a meal of the plan) or `?session=ID` (a cooking outside the plan).
 */
export function FinishedPage() {
  const { t } = useTranslation('cooking');
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const session = positiveInt(params.get('session'));
  const ref: CardRef = session !== null ? { slot_id: null, session_id: session } : { slot_id: positiveInt(params.get('slot')), session_id: null };
  const card = useFinalCard(ref);
  const back = `/recipes/${id}`;

  return (
    <div className="flex min-h-dvh flex-col bg-background">
      <main id="main" className="mx-auto flex w-full max-w-xl flex-1 flex-col gap-5 px-4 pb-8 pt-[calc(env(safe-area-inset-top)+2rem)]">
        <div className="flex flex-col items-center gap-2 text-center">
          <span aria-hidden className="flex size-14 items-center justify-center rounded-full bg-accent text-accent-foreground">
            <PartyPopper className="size-7" />
          </span>
          <h1 className="text-2xl font-bold">{t('done.title')}</h1>
          <p className="text-muted-foreground">{t('done.description')}</p>
        </div>
        {card.data ? (
          <MealCardView card={card.data} onClosed={() => navigate(back)} />
        ) : card.isError ? (
          <p className="text-center text-muted-foreground">{t('done.noCard')}</p>
        ) : (
          <div aria-busy="true">
            <span className="sr-only">{t('common:loading')}</span>
            <Skeleton className="h-40 w-full rounded-2xl" />
          </div>
        )}
        <Button asChild size="lg" className="w-full">
          <Link to={back}>{t('done.close')}</Link>
        </Button>
      </main>
    </div>
  );
}
