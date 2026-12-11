import { forwardRef, type ButtonHTMLAttributes, type HTMLAttributes, type ReactNode } from 'react';

import { cn } from '../../lib/cn';

/**
 * Meaning of a chip: `success` = good news (e.g. "in casa"), `warning` = something to
 * check, `danger` = a problem, `info` = neutral information, `accent` = highlighted,
 * `neutral` otherwise. Colour is never the only signal: always pair it with a text
 * (and ideally an icon).
 */
export type ChipTone = 'neutral' | 'accent' | 'success' | 'warning' | 'danger' | 'info';

const TONES: Record<ChipTone, string> = {
  neutral: 'bg-muted text-foreground',
  accent: 'bg-accent text-accent-foreground',
  success: 'bg-success-soft text-success',
  warning: 'bg-warning-soft text-warning',
  danger: 'bg-danger-soft text-danger',
  info: 'bg-info-soft text-info',
};

const BASE =
  'inline-flex max-w-full items-center gap-1.5 rounded-full font-medium [&_svg]:size-4 [&_svg]:shrink-0';

export interface ChipProps extends HTMLAttributes<HTMLSpanElement> {
  tone?: ChipTone;
  /** Icon before the text (decorative: mark it `aria-hidden`). */
  icon?: ReactNode;
}

/** Small read-only label (status, tag, category). */
export const Chip = forwardRef<HTMLSpanElement, ChipProps>(function Chip(
  { tone = 'neutral', icon, className, children, ...props },
  ref,
) {
  return (
    <span ref={ref} className={cn(BASE, 'px-2.5 py-1 text-xs', TONES[tone], className)} {...props}>
      {icon}
      <span className="truncate">{children}</span>
    </span>
  );
});

export interface ChipButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** Toggle state (filters, selections): exposed as `aria-pressed`. */
  selected?: boolean;
  icon?: ReactNode;
}

/** Selectable chip (filters, quick choices), with a 44 px touch target. */
export const ChipButton = forwardRef<HTMLButtonElement, ChipButtonProps>(function ChipButton(
  { selected = false, icon, className, children, type, ...props },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type ?? 'button'}
      aria-pressed={selected}
      className={cn(
        BASE,
        'min-h-touch border px-4 text-sm transition-colors disabled:opacity-50',
        selected
          ? 'border-primary bg-accent text-accent-foreground'
          : 'border-border bg-surface text-foreground hover:bg-muted',
        className,
      )}
      {...props}
    >
      {icon}
      <span className="truncate">{children}</span>
    </button>
  );
});
