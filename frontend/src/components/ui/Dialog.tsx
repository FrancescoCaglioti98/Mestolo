import * as RadixDialog from '@radix-ui/react-dialog';
import type { ReactNode } from 'react';

import { cn } from '../../lib/cn';
import { CloseButton, Overlay } from './overlay';

export interface DialogProps {
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  /** Element that opens the dialog (wrapped with `asChild`: pass a Button). */
  trigger?: ReactNode;
  title: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  /** Buttons at the bottom (e.g. "Annulla" + "Elimina"); wrap closing ones in `DialogClose`. */
  footer?: ReactNode;
  className?: string;
}

/**
 * Short modal decision (confirmations, errors with reasons). Centered on
 * desktop; anchored to the bottom like a sheet on phones (PIANO §5).
 */
export function Dialog({
  open,
  onOpenChange,
  trigger,
  title,
  description,
  children,
  footer,
  className,
}: DialogProps) {
  return (
    <RadixDialog.Root open={open} onOpenChange={onOpenChange}>
      {trigger && <RadixDialog.Trigger asChild>{trigger}</RadixDialog.Trigger>}
      <RadixDialog.Portal>
        <Overlay />
        <RadixDialog.Content
          {...(description ? {} : { 'aria-describedby': undefined })}
          className={cn(
            'fixed inset-x-0 bottom-0 z-50 flex max-h-[88dvh] flex-col gap-4 rounded-t-3xl bg-surface p-5 text-foreground shadow-raised',
            'pb-[calc(1.25rem_+_env(safe-area-inset-bottom))] motion-safe:data-[state=open]:animate-slide-up',
            'md:inset-auto md:left-1/2 md:top-1/2 md:w-full md:max-w-md md:-translate-x-1/2 md:-translate-y-1/2 md:rounded-3xl md:pb-5',
            'md:motion-safe:data-[state=open]:animate-fade-in',
            className,
          )}
        >
          <div className="flex items-start gap-2">
            <div className="min-w-0 flex-1 pt-2">
              <RadixDialog.Title className="text-lg font-semibold leading-snug">{title}</RadixDialog.Title>
              {description && (
                <RadixDialog.Description className="mt-1 text-sm text-muted-foreground">
                  {description}
                </RadixDialog.Description>
              )}
            </div>
            <CloseButton className="-mr-2 -mt-1" />
          </div>
          {children && <div className="min-h-0 overflow-y-auto">{children}</div>}
          {footer && <div className="flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">{footer}</div>}
        </RadixDialog.Content>
      </RadixDialog.Portal>
    </RadixDialog.Root>
  );
}

/** Wrap a footer button so that clicking it closes the dialog. */
export const DialogClose = RadixDialog.Close;
