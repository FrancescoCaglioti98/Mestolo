import { useTranslation } from 'react-i18next';

import { Button, Card, useToast } from '../../components/ui';
import { useAnswerQuestion } from './api';
import { productName } from './format';
import { HomeSection } from './HomeSection';
import type { QuestionAnswer, UrgentQuestion } from './types';

const ANSWERS: readonly QuestionAnswer[] = ['enough', 'running_low', 'finished'];

/**
 * Section 3, the urgent questions about the pantry (PIANO.md §4.8 rule 12): at most 2,
 * chosen by the server. Each one is optional (ignoring it changes nothing) and answered
 * with one tap: Abbastanza / Sta finendo / Finito.
 */
export function UrgentQuestions({ questions }: { questions: UrgentQuestion[] }) {
  const { t } = useTranslation('today');
  if (questions.length === 0) return null;
  return (
    <HomeSection id="today-questions" title={t('questions.title')} hint={t('questions.hint')}>
      {questions.map((question) => (
        <QuestionCard key={question.item_key} question={question} />
      ))}
    </HomeSection>
  );
}

function QuestionCard({ question }: { question: UrgentQuestion }) {
  const { t, i18n } = useTranslation('today');
  const { toast } = useToast();
  const answer = useAnswerQuestion();
  const name = productName(question, i18n.language);

  // `mutateAsync`: the answered question leaves the home when it is read again, so the
  // callbacks of `mutate` would never run (the card is unmounted by then).
  const reply = async (value: QuestionAnswer) => {
    try {
      await answer.mutateAsync({ key: question.item_key, answer: value });
      toast({ title: t(`questions.done.${value}`, { name }), tone: 'success' });
    } catch {
      toast({ title: t('errors.save'), tone: 'danger' });
    }
  };

  return (
    <Card role="group" aria-label={t('questions.label', { name })} data-question={question.item_key} className="p-4">
      <p className="font-semibold">{t('questions.text', { name })}</p>
      <p className="text-sm text-muted-foreground">{t(`questions.reason.${question.reason}`)}</p>
      <div className="mt-2 flex flex-wrap gap-2">
        {ANSWERS.map((value) => (
          <Button key={value} variant="secondary" disabled={answer.isPending} onClick={() => void reply(value)}>
            {t(`questions.answer.${value}`)}
          </Button>
        ))}
      </div>
    </Card>
  );
}
