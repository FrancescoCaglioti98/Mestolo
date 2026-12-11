import * as RadixDialog from '@radix-ui/react-dialog';
import type { ReactNode } from 'react';

import { cn } from '../../lib/cn';
import { CloseButton, Overlay } from './overlay';

export interface SheetProps {
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  /** Element that opens the sheet (wrapped with `asChild`: pass a Button). */
  trigger?: ReactNode;
  /** Heading of the sheet, announced to screen readers. */
  title: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  /** Actions pinned at the bottom (e.g. "Salva"), always reachable with the thumb. */
  footer?: ReactNode;
  className?: string;
}

/**
 * Bottom sheet on phones, side panel on desktop (PIANO §5: bottom sheets instead
 * of modals on the phone). Focus is trapped inside; Esc, the close button and a
 * tap on the backdrop close it.
 */
export function Sheet({
  open,
  onOpenChange,
  trigger,
  title,
  description,
  children,
  footer,
  className,
}: SheetProps) {
  return (
    <RadixDialog.Root open={open} onOpenChange={onOpenChange}>
      {trigger && <RadixDialog.Trigger asChild>{trigger}</RadixDialog.Trigger>}
      <RadixDialog.Portal>
        <Overlay />
        <RadixDialog.Content
          {...(description ? {} : { 'aria-describedby': undefined })}
          className={cn(
            'fixed inset-x-0 bottom-0 z-50 flex max-h-[88dvh] flex-col rounded-t-3xl bg-surface text-foreground shadow-raised',
            'pb-[env(safe-area-inset-bottom)] motion-safe:data-[state=open]:animate-slide-up',
            'md:inset-y-0 md:left-auto md:right-0 md:max-h-none md:w-[26rem] md:rounded-none md:rounded-l-3xl md:pb-0',
            'md:motion-safe:data-[state=open]:animate-slide-in-right',
            className,
          )}
        >
          <div aria-hidden className="mx-auto mt-2 h-1.5 w-10 rounded-full bg-border md:hidden" />
          <div className="flex items-start gap-2 px-5 pb-2 pt-3 md:pt-5">
            <div className="min-w-0 flex-1 pt-2">
              <RadixDialog.Title className="text-lg font-semibold leading-snug">{title}</RadixDialog.Title>
              {description && (
                <RadixDialog.Description className="mt-1 text-sm text-muted-foreground">
                  {description}
                </RadixDialog.Description>
              )}
            </div>
            <CloseButton className="-mr-2" />
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto px-5 pb-5">{children}</div>
          {footer && (
            <div className="flex flex-wrap justify-end gap-2 border-t border-border px-5 py-3">{footer}</div>
          )}
        </RadixDialog.Content>
      </RadixDialog.Portal>
    </RadixDialog.Root>
  );
}

/** Wrap a button inside a Sheet or Dialog so that clicking it closes the sheet. */
export const SheetClose = RadixDialog.Close;
