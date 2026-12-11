import { forwardRef, useId, type InputHTMLAttributes } from 'react';

import { cn } from '../../lib/cn';

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  /** Visible label (translated). Required: placeholders are not labels. */
  label: string;
  /** Hide the label visually (it stays for screen readers), e.g. in a search bar. */
  hideLabel?: boolean;
  /** Help text under the field. */
  hint?: string;
  /** Error text: marks the field invalid and replaces the hint. */
  error?: string;
}

/** Text field with label, hint and error, linked for screen readers. */
export const Input = forwardRef<HTMLInputElement, InputProps>(function Input(
  { label, hideLabel = false, hint, error, id, className, ...props },
  ref,
) {
  const generatedId = useId();
  const inputId = id ?? generatedId;
  const messageId = `${inputId}-message`;
  const message = error ?? hint;
  return (
    <div className={cn('flex flex-col gap-1.5', className)}>
      <label htmlFor={inputId} className={cn('text-sm font-medium', hideLabel && 'sr-only')}>
        {label}
      </label>
      <input
        ref={ref}
        id={inputId}
        aria-invalid={error ? true : undefined}
        aria-describedby={message ? messageId : undefined}
        className={cn(
          'min-h-touch w-full rounded-xl border bg-surface px-3.5 text-base text-foreground',
          'placeholder:text-muted-foreground disabled:opacity-50',
          error ? 'border-danger' : 'border-border',
        )}
        {...props}
      />
      {message && (
        <p id={messageId} className={cn('text-sm', error ? 'text-danger' : 'text-muted-foreground')}>
          {message}
        </p>
      )}
    </div>
  );
});
