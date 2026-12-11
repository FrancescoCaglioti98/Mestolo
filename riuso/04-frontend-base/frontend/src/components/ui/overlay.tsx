import * as RadixDialog from '@radix-ui/react-dialog';
import { X } from 'lucide-react';
import { useTranslation } from 'react-i18next';

import { cn } from '../../lib/cn';

/** Dimmed backdrop shared by Sheet and Dialog. */
export function Overlay() {
  return (
    <RadixDialog.Overlay className="fixed inset-0 z-40 bg-overlay/50 motion-safe:data-[state=open]:animate-fade-in" />
  );
}

/** Round "close" button in the corner of a Sheet or Dialog (translated label). */
export function CloseButton({ className }: { className?: string }) {
  const { t } = useTranslation('common');
  return (
    <RadixDialog.Close
      aria-label={t('actions.close')}
      className={cn(
        'inline-flex size-11 shrink-0 items-center justify-center rounded-full text-muted-foreground',
        'transition-colors hover:bg-muted hover:text-foreground',
        className,
      )}
    >
      <X aria-hidden className="size-5" />
    </RadixDialog.Close>
  );
}
