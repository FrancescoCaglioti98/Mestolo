import { act, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { renderUi } from '../../test/render';
import { Button } from './Button';
import { useToast, type ToastOptions } from './toast-context';

function Trigger(options: ToastOptions) {
  const { toast } = useToast();
  return <Button onClick={() => toast(options)}>Mostra</Button>;
}

describe('Toast', () => {
  it('shows a toast that can be closed with the translated button', async () => {
    const { user } = renderUi(<Trigger title="Modifiche salvate" description="Tutto a posto" tone="success" />);
    await user.click(screen.getByRole('button', { name: 'Mostra' }));
    expect(await screen.findByText('Modifiche salvate')).toBeInTheDocument();
    expect(screen.getByText('Tutto a posto')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Chiudi' }));
    expect(screen.queryByText('Modifiche salvate')).not.toBeInTheDocument();
  });

  it('runs the action ("Annulla") once and closes', async () => {
    const onUndo = vi.fn();
    const { user } = renderUi(<Trigger title="Ricetta eliminata" action={{ label: 'Annulla', onClick: onUndo }} />);
    await user.click(screen.getByRole('button', { name: 'Mostra' }));
    await user.click(await screen.findByRole('button', { name: 'Annulla' }));
    expect(onUndo).toHaveBeenCalledOnce();
    expect(screen.queryByText('Ricetta eliminata')).not.toBeInTheDocument();
  });

  it('takes taps only on the toast, not on the rest of the notifications area (FIX-19)', async () => {
    const { user } = renderUi(<Trigger title="Salvato" />);
    await user.click(screen.getByRole('button', { name: 'Mostra' }));
    const item = (await screen.findByText('Salvato')).closest('li')!;
    // Tailwind is not loaded in jsdom: the classes are the contract, the E2E (shell.spec.ts,
    // shopping-cart.spec.ts) proves the taps in a real browser.
    expect(item).toHaveClass('pointer-events-auto');
    expect(item.closest('ol')).toHaveClass('pointer-events-none');
  });

  it('disappears by itself after its duration', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const { user } = renderUi(<Trigger title="Salvato" duration={1000} />);
      await user.click(screen.getByRole('button', { name: 'Mostra' }));
      expect(await screen.findByText('Salvato')).toBeInTheDocument();
      await act(() => vi.advanceTimersByTimeAsync(1500));
      expect(screen.queryByText('Salvato')).not.toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });

  it('useToast outside the provider is a programming error', () => {
    function Orphan() {
      useToast();
      return null;
    }
    // React reports the render error to the console and jsdom to window.onerror: keep the output clean.
    vi.spyOn(console, 'error').mockImplementation(() => {});
    const silence = (event: ErrorEvent) => event.preventDefault();
    window.addEventListener('error', silence);
    try {
      expect(() => render(<Orphan />)).toThrow(/ToastProvider/);
    } finally {
      window.removeEventListener('error', silence);
    }
  });
});
