import { Slot } from '@radix-ui/react-slot';
import { ImageOff } from 'lucide-react';
import { forwardRef, type HTMLAttributes } from 'react';

import { cn } from '../../lib/cn';

export interface CardProps extends HTMLAttributes<HTMLDivElement> {
  /** Render the only child (e.g. a router `<Link>`) as the card: the whole card is clickable. */
  asChild?: boolean;
}

export const Card = forwardRef<HTMLDivElement, CardProps>(function Card(
  { asChild = false, className, ...props },
  ref,
) {
  const Component = asChild ? Slot : 'div';
  return (
    <Component
      ref={ref}
      className={cn(
        'block overflow-hidden rounded-2xl border border-border/70 bg-surface text-foreground shadow-card',
        asChild && 'transition-shadow hover:shadow-raised',
        className,
      )}
      {...props}
    />
  );
});

export interface CardMediaProps {
  /** Photo URL; without it a neutral placeholder is shown. */
  src?: string | null;
  /** Alternative text of the photo (translated or user content); empty for a decorative photo. */
  alt?: string;
  className?: string;
}

/** Large photo at the top of a card (16:9); a placeholder when there is no photo. */
export function CardMedia({ src, alt = '', className }: CardMediaProps) {
  return (
    <div className={cn('aspect-video w-full overflow-hidden bg-muted', className)}>
      {src ? (
        <img src={src} alt={alt} loading="lazy" className="size-full object-cover" />
      ) : (
        <div
          aria-hidden
          className="flex size-full items-center justify-center bg-gradient-to-br from-accent to-muted text-accent-foreground"
        >
          <ImageOff className="size-8 opacity-60" />
        </div>
      )}
    </div>
  );
}

export function CardBody({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('flex flex-col gap-1.5 p-4', className)} {...props} />;
}

export function CardTitle({ className, ...props }: HTMLAttributes<HTMLHeadingElement>) {
  return <h3 className={cn('text-lg font-semibold leading-snug', className)} {...props} />;
}

export function CardDescription({ className, ...props }: HTMLAttributes<HTMLParagraphElement>) {
  return <p className={cn('text-sm text-muted-foreground', className)} {...props} />;
}

export function CardFooter({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('flex flex-wrap items-center gap-2 px-4 pb-4', className)} {...props} />;
}
