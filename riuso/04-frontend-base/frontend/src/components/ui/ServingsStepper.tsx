import { Minus, Plus } from 'lucide-react';
import { useTranslation } from 'react-i18next';

import { cn } from '../../lib/cn';
import { Button } from './Button';

export interface ServingsStepperProps {
  value: number;
  onChange: (value: number) => void;
  min?: number;
  max?: number;
  className?: string;
}

/**
 * "− N porzioni +" selector (PIANO §4.13). It only chooses a number: the
 * scaled quantities come from the server (`?servings=N`, T16).
 */
export function ServingsStepper({ value, onChange, min = 1, max = 99, className }: ServingsStepperProps) {
  const { t } = useTranslation('common');
  return (
    <div
      role="group"
      aria-label={t('servings.label')}
      className={cn('inline-flex items-center gap-1 rounded-2xl border border-border bg-surface p-1', className)}
    >
      <Button
        variant="ghost"
        size="icon"
        aria-label={t('servings.decrease')}
        disabled={value <= min}
        onClick={() => onChange(Math.max(min, value - 1))}
      >
        <Minus aria-hidden />
      </Button>
      <output aria-live="polite" className="min-w-[7rem] px-1 text-center font-semibold tabular-nums">
        {t('servings.count', { count: value })}
      </output>
      <Button
        variant="ghost"
        size="icon"
        aria-label={t('servings.increase')}
        disabled={value >= max}
        onClick={() => onChange(Math.min(max, value + 1))}
      >
        <Plus aria-hidden />
      </Button>
    </div>
  );
}
