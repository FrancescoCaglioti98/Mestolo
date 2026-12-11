import { Minus, Plus } from 'lucide-react';

import { cn } from '../../lib/cn';
import { MAX_SERVINGS } from '../../lib/limits';
import { Button } from './Button';

export interface StepperProps {
  value: number;
  onChange: (value: number) => void;
  /** Accessible name of the group (translated), e.g. "Persone di casa". */
  label: string;
  /** Text of the current value (translated, pluralised), e.g. "2 persone". */
  valueText: string;
  /** Accessible names of the two buttons (translated). */
  decreaseLabel: string;
  increaseLabel: string;
  min?: number;
  /** Default `MAX_SERVINGS` (`src/lib/limits.ts`), the maximum the API accepts. */
  max?: number;
  className?: string;
}

/**
 * "− N +" selector for a small whole number (people, servings). The buttons are
 * 44 px touch targets and stop at `min`/`max`; the value is announced politely.
 */
export function Stepper({
  value,
  onChange,
  label,
  valueText,
  decreaseLabel,
  increaseLabel,
  min = 1,
  max = MAX_SERVINGS,
  className,
}: StepperProps) {
  return (
    <div
      role="group"
      aria-label={label}
      className={cn('inline-flex items-center gap-1 rounded-2xl border border-border bg-surface p-1', className)}
    >
      <Button
        variant="ghost"
        size="icon"
        aria-label={decreaseLabel}
        disabled={value <= min}
        onClick={() => onChange(Math.max(min, value - 1))}
      >
        <Minus aria-hidden />
      </Button>
      <output aria-live="polite" className="min-w-[7rem] px-1 text-center font-semibold tabular-nums">
        {valueText}
      </output>
      <Button
        variant="ghost"
        size="icon"
        aria-label={increaseLabel}
        disabled={value >= max}
        onClick={() => onChange(Math.min(max, value + 1))}
      >
        <Plus aria-hidden />
      </Button>
    </div>
  );
}
