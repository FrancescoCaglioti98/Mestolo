import { Check, Sparkles, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';

import { Button } from '../../components/ui';
import type { PlanActions } from './usePlanActions';

/**
 * Proponimi at the top of the plan (PIANO.md §4.5, §5.3): "Proponimi" makes a draft for
 * every empty meal of the shown week from today; with drafts on screen, "Accetta tutto"
 * and "Scarta le proposte" appear next to it. Each is one tap.
 */
export function ProposeActions({
  monday,
  drafts,
  actions,
}: {
  monday: string;
  drafts: boolean;
  actions: PlanActions;
}) {
  const { t } = useTranslation('plan');
  return (
    <>
      <Button
        variant={drafts ? 'secondary' : 'primary'}
        title={t('proposals.proposeHint')}
        disabled={actions.busy}
        loading={actions.proposing}
        onClick={() => actions.propose(monday)}
      >
        {!actions.proposing && <Sparkles aria-hidden />}
        {t('proposals.propose')}
      </Button>
      {drafts && (
        <>
          <Button disabled={actions.busy} loading={actions.accepting} onClick={() => actions.acceptAll(monday)}>
            {!actions.accepting && <Check aria-hidden />}
            {t('proposals.acceptAll')}
          </Button>
          <Button variant="ghost" className="px-3" disabled={actions.busy} onClick={() => actions.discardAll(monday)}>
            <X aria-hidden />
            {t('proposals.discard')}
          </Button>
        </>
      )}
    </>
  );
}
