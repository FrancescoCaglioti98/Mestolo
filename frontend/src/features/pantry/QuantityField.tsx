import { useTranslation } from 'react-i18next';

import { ChipButton, Input } from '../../components/ui';
import type { QuantityUnit } from './types';

export interface QuantityValue {
  /** The typed amount, as text ("1,5"). */
  text: string;
  unit: QuantityUnit;
}

/**
 * An optional quantity: a number and one unit chip ("pezzi, peso, confezioni", §4.8).
 * The units offered depend on the product (`catalogUnits`, `productUnits`, `TEXT_UNITS`).
 */
export function QuantityField({
  label,
  value,
  units,
  onChange,
}: {
  label: string;
  value: QuantityValue;
  units: readonly QuantityUnit[];
  onChange: (value: QuantityValue) => void;
}) {
  const { t } = useTranslation('pantry');
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1.5 text-sm font-medium">{label}</legend>
      <div className="flex flex-wrap items-end gap-2">
        <Input
          label={t('addSheet.amount')}
          hideLabel
          inputMode="decimal"
          className="w-28"
          value={value.text}
          onChange={(event) => onChange({ ...value, text: event.target.value })}
        />
        <div role="group" aria-label={t('addSheet.unit')} className="flex flex-wrap gap-2">
          {units.map((unit) => (
            <ChipButton key={unit} selected={value.unit === unit} onClick={() => onChange({ ...value, unit })}>
              {t(`units.${unit}`)}
            </ChipButton>
          ))}
        </div>
      </div>
    </fieldset>
  );
}
