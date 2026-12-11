import { Slot, Slottable } from '@radix-ui/react-slot';
import { LoaderCircle } from 'lucide-react';
import { forwardRef, type ButtonHTMLAttributes } from 'react';

import { cn } from '../../lib/cn';

export type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger';
/** Every size keeps a touch target of at least 44 px (PIANO §5). */
export type ButtonSize = 'md' | 'lg' | 'icon';

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  /** Render the only child (e.g. a router `<Link>`) with the button styles. */
  asChild?: boolean;
  /** Show a spinner and disable the button while an action is running. */
  loading?: boolean;
}

const VARIANTS: Record<ButtonVariant, string> = {
  primary: 'bg-primary text-primary-foreground shadow-sm hover:bg-primary/90',
  secondary: 'border border-border bg-surface text-foreground hover:bg-muted',
  ghost: 'text-foreground hover:bg-muted',
  danger: 'bg-danger-solid text-danger-solid-foreground shadow-sm hover:bg-danger-solid/90',
};

const SIZES: Record<ButtonSize, string> = {
  md: 'min-h-touch px-4 text-sm',
  lg: 'min-h-[3.25rem] px-6 text-base',
  icon: 'size-11 shrink-0 p-0',
};

function buttonClasses({
  variant = 'primary',
  size = 'md',
  className,
}: Pick<ButtonProps, 'variant' | 'size' | 'className'> = {}): string {
  return cn(
    'inline-flex select-none items-center justify-center gap-2 rounded-xl font-medium',
    'transition-colors disabled:pointer-events-none disabled:opacity-50',
    '[&_svg]:size-5 [&_svg]:shrink-0',
    VARIANTS[variant],
    SIZES[size],
    className,
  );
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant, size, asChild = false, loading = false, className, children, disabled, type, ...props },
  ref,
) {
  const Component = asChild ? Slot : 'button';
  return (
    <Component
      ref={ref}
      className={buttonClasses({ variant, size, className })}
      // A plain <button> inside a form must not submit by accident.
      type={asChild ? undefined : (type ?? 'button')}
      disabled={asChild ? undefined : disabled || loading}
      aria-busy={loading || undefined}
      {...props}
    >
      {loading && <LoaderCircle aria-hidden className="animate-spin" />}
      <Slottable>{children}</Slottable>
    </Component>
  );
});
