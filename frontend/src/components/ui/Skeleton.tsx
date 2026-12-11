import type { HTMLAttributes } from 'react';

import { cn } from '../../lib/cn';

/**
 * Placeholder block shown while data loads (size it with `className`). It is
 * hidden from screen readers: mark the loading region with `aria-busy` and a
 * translated label instead.
 */
export function Skeleton({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      aria-hidden
      data-skeleton=""
      className={cn('rounded-xl bg-muted motion-safe:animate-pulse', className)}
      {...props}
    />
  );
}
