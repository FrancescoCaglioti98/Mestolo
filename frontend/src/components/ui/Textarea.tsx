import { forwardRef, useId, type TextareaHTMLAttributes } from 'react';

import { cn } from '../../lib/cn';

export interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  /** Visible label (translated). Required: placeholders are not labels. */
  label: string;
  hideLabel?: boolean;
  /** Help text under the field. */
  hint?: string;
  /** Error text: marks the field invalid and replaces the hint. */
  error?: string;
}

/** Multi-line text field (pasted ingredients and steps, notes), like `Input`. */
export const Textarea = forwardRef<HTMLTextAreaElement, TextareaProps>(function Textarea(
  { label, hideLabel = false, hint, error, id, className, rows = 6, ...props },
  ref,
) {
  const generatedId = useId();
  const fieldId = id ?? generatedId;
  const messageId = `${fieldId}-message`;
  const message = error ?? hint;
  return (
    <div className={cn('flex flex-col gap-1.5', className)}>
      <label htmlFor={fieldId} className={cn('text-sm font-medium', hideLabel && 'sr-only')}>
        {label}
      </label>
      <textarea
        ref={ref}
        id={fieldId}
        rows={rows}
        aria-invalid={error ? true : undefined}
        aria-describedby={message ? messageId : undefined}
        className={cn(
          'min-h-touch w-full rounded-xl border bg-surface px-3.5 py-2.5 text-base leading-relaxed text-foreground',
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
