import type { ReactNode } from 'react';

import { cn } from '../../lib/cn';

export interface EmptyStateProps {
  /** Large decorative icon (mark it `aria-hidden`). */
  icon?: ReactNode;
  title: ReactNode;
  description?: ReactNode;
  /** Useful next steps (PIANO §5: an empty recipe book offers "Importa da link"…). */
  actions?: ReactNode;
  /** Heading level of the title: `h1` when the empty state is the whole page. */
  titleAs?: 'h1' | 'h2' | 'h3';
  className?: string;
}

/** What to show when a list is empty: say why and offer the next step. */
export function EmptyState({
  icon,
  title,
  description,
  actions,
  titleAs: Title = 'h2',
  className,
}: EmptyStateProps) {
  return (
    <section
      className={cn(
        'flex flex-col items-center gap-3 rounded-3xl border border-dashed border-border px-6 py-10 text-center',
        className,
      )}
    >
      {icon && (
        <div className="flex size-14 items-center justify-center rounded-2xl bg-accent text-accent-foreground [&_svg]:size-7">
          {icon}
        </div>
      )}
      <Title className="text-lg font-semibold">{title}</Title>
      {description && <p className="max-w-sm text-sm text-muted-foreground">{description}</p>}
      {actions && <div className="mt-2 flex flex-wrap justify-center gap-2">{actions}</div>}
    </section>
  );
}
