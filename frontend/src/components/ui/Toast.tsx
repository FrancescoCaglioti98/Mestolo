import * as RadixToast from '@radix-ui/react-toast';
import { CircleAlert, CircleCheck, X } from 'lucide-react';
import { useCallback, useMemo, useRef, useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';

import { cn } from '../../lib/cn';
import { ToastContext, type ToastApi, type ToastOptions } from './toast-context';

interface ToastItem extends ToastOptions {
  id: number;
  open: boolean;
}

const DEFAULT_DURATION = 5000;
/** A toast with an action ("Annulla") stays longer: the user must have time to use it. */
const ACTION_DURATION = 8000;

const TONE_ICON = {
  neutral: null,
  success: <CircleCheck aria-hidden className="text-success" />,
  danger: <CircleAlert aria-hidden className="text-danger" />,
} as const;

/**
 * Toast provider and viewport (Radix Toast): toasts are announced to screen
 * readers, pause on hover/focus and can be swiped away. Above the bottom
 * navigation on phones, bottom-right on desktop. The viewport itself never takes a tap
 * (only the toasts do): a control next to a toast stays usable.
 */
export function ToastProvider({ children }: { children: ReactNode }) {
  const { t } = useTranslation('common');
  const [items, setItems] = useState<ToastItem[]>([]);
  const nextId = useRef(0);

  const api = useMemo<ToastApi>(
    () => ({
      toast: (options) => {
        nextId.current += 1;
        const id = nextId.current;
        setItems((current) => [...current, { ...options, id, open: true }]);
        return id;
      },
      dismiss: (id) => setItems((current) => current.filter((item) => item.id !== id)),
    }),
    [],
  );

  const remove = useCallback((id: number) => {
    setItems((current) => current.filter((item) => item.id !== id));
  }, []);

  return (
    <ToastContext.Provider value={api}>
      <RadixToast.Provider label={t('toast.label')} swipeDirection="down">
        {children}
        {items.map((item) => (
          <RadixToast.Root
            key={item.id}
            open={item.open}
            onOpenChange={(open) => {
              if (!open) remove(item.id);
            }}
            duration={item.duration ?? (item.action ? ACTION_DURATION : DEFAULT_DURATION)}
            className={cn(
              'pointer-events-auto flex items-center gap-3 rounded-2xl border border-border bg-surface p-3 pl-4 text-foreground shadow-raised',
              '[&_svg]:size-5 [&_svg]:shrink-0 motion-safe:data-[state=open]:animate-scale-in',
              'data-[swipe=move]:translate-y-[var(--radix-toast-swipe-move-y)]',
            )}
          >
            {TONE_ICON[item.tone ?? 'neutral']}
            <div className="min-w-0 flex-1">
              <RadixToast.Title className="text-sm font-medium">{item.title}</RadixToast.Title>
              {item.description && (
                <RadixToast.Description className="text-sm text-muted-foreground">
                  {item.description}
                </RadixToast.Description>
              )}
            </div>
            {item.action && (
              <RadixToast.Action
                altText={item.action.label}
                onClick={item.action.onClick}
                className="min-h-touch shrink-0 rounded-xl px-3 text-sm font-semibold text-primary hover:bg-muted"
              >
                {item.action.label}
              </RadixToast.Action>
            )}
            <RadixToast.Close
              aria-label={t('actions.close')}
              className="inline-flex size-11 shrink-0 items-center justify-center rounded-full text-muted-foreground hover:bg-muted"
            >
              <X aria-hidden />
            </RadixToast.Close>
          </RadixToast.Root>
        ))}
        <RadixToast.Viewport
          label={t('toast.viewport')}
          className={cn(
            // Only the toasts take taps: the padding and the gaps of the viewport let them
            // through to the page underneath (FIX-19).
            'pointer-events-none fixed inset-x-0 z-[60] mx-auto flex w-full max-w-md flex-col gap-2 p-4 outline-none',
            'bottom-[calc(4.25rem_+_env(safe-area-inset-bottom))]',
            'md:bottom-0 md:left-auto md:right-0 md:mx-0',
          )}
        />
      </RadixToast.Provider>
    </ToastContext.Provider>
  );
}
