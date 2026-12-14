import { useTranslation } from 'react-i18next';

import { useMealCards } from './api';
import { MealCardView } from './MealCardView';

/**
 * "Card dei pasti appena fatti" (PIANO.md §4.9, section 2 of the home): the open cards,
 * the most recent first. Hidden when there are none (and while loading or on an error:
 * the cards are optional, nothing to wait for).
 */
export function MealCardsSection() {
  const { t } = useTranslation('cards');
  const { data: cards } = useMealCards();
  if (!cards || cards.length === 0) return null;
  return (
    <section aria-labelledby="meal-cards-title" className="flex flex-col gap-3">
      <h2 id="meal-cards-title" className="text-xl font-semibold">
        {t('section')}
      </h2>
      {cards.map((card) => (
        <MealCardView key={card.slot_id} card={card} />
      ))}
    </section>
  );
}
