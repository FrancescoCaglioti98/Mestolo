import { createContext, useContext } from 'react';

export type ToastTone = 'neutral' | 'success' | 'danger';

export interface ToastOptions {
  /** Short message (translated). */
  title: string;
  description?: string;
  tone?: ToastTone;
  /** One action, typically "Annulla" after a deletion (PIANO §5). */
  action?: { label: string; onClick: () => void };
  /** Milliseconds before it disappears (default 5000; longer with an action). */
  duration?: number;
}

export interface ToastApi {
  /** Show a toast; returns its id. */
  toast: (options: ToastOptions) => number;
  /** Close a toast before its time. */
  dismiss: (id: number) => void;
}

export const ToastContext = createContext<ToastApi | null>(null);

/** Show toasts from any component under `<ToastProvider>` (mounted in `App`). */
export function useToast(): ToastApi {
  const api = useContext(ToastContext);
  if (!api) throw new Error('useToast must be used inside <ToastProvider>');
  return api;
}
