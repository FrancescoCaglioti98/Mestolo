import { forwardRef, useId, type ButtonHTMLAttributes } from 'react';

import { cn } from '../../lib/cn';

export interface SwitchProps
  extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'onChange' | 'role' | 'aria-checked'> {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  /** Visible label (translated). */
  label: string;
  /** Help text under the label. */
  description?: string;
}

/**
 * On/off setting that takes effect at once (no "Save" button): label and
 * description on the left, the switch on the right. The whole switch is a
 * 44 px touch target; screen readers hear a `switch` with its state.
 */
export const Switch = forwardRef<HTMLButtonElement, SwitchProps>(function Switch(
  { checked, onCheckedChange, label, description, id, className, disabled, ...props },
  ref,
) {
  const generatedId = useId();
  const switchId = id ?? generatedId;
  const labelId = `${switchId}-label`;
  const descriptionId = `${switchId}-description`;
  return (
    <div className={cn('flex items-center justify-between gap-4', className)}>
      <div className="min-w-0">
        <label id={labelId} htmlFor={switchId} className="text-sm font-medium">
          {label}
        </label>
        {description && (
          <p id={descriptionId} className="text-sm text-muted-foreground">
            {description}
          </p>
        )}
      </div>
      <button
        ref={ref}
        id={switchId}
        type="button"
        role="switch"
        aria-checked={checked}
        aria-labelledby={labelId}
        aria-describedby={description ? descriptionId : undefined}
        disabled={disabled}
        onClick={() => onCheckedChange(!checked)}
        className="group inline-flex min-h-touch min-w-touch shrink-0 items-center justify-center rounded-full disabled:opacity-50"
        {...props}
      >
        <span
          aria-hidden
          className={cn(
            'relative inline-flex h-7 w-12 items-center rounded-full border transition-colors',
            'group-focus-visible:ring-2 group-focus-visible:ring-ring group-focus-visible:ring-offset-2',
            checked ? 'border-primary bg-primary' : 'border-border bg-muted',
          )}
        >
          <span
            className={cn(
              'absolute left-0.5 size-6 rounded-full bg-surface shadow-card transition-transform motion-reduce:transition-none',
              checked && 'translate-x-5',
            )}
          />
        </span>
      </button>
    </div>
  );
});
