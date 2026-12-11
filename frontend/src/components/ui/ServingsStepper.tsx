import { useTranslation } from 'react-i18next';

import { MAX_SERVINGS } from '../../lib/limits';
import { Stepper } from './Stepper';

export interface ServingsStepperProps {
  value: number;
  onChange: (value: number) => void;
  min?: number;
  /** Default `MAX_SERVINGS`, the same maximum as the API (`backend/app/domain/limits.py`). */
  max?: number;
  className?: string;
}

/**
 * "− N porzioni +" selector (recipe page, cooking mode). It only chooses a number:
 * the scaled quantities come from the server (`?servings=N`, T10).
 */
export function ServingsStepper({ value, onChange, min = 1, max = MAX_SERVINGS, className }: ServingsStepperProps) {
  const { t } = useTranslation('common');
  return (
    <Stepper
      value={value}
      onChange={onChange}
      min={min}
      max={max}
      className={className}
      label={t('servings.label')}
      valueText={t('servings.count', { count: value })}
      decreaseLabel={t('servings.decrease')}
      increaseLabel={t('servings.increase')}
    />
  );
}
