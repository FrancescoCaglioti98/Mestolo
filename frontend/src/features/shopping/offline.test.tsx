import { act, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { renderUi } from '../../test/render';
import { ShoppingPage } from './ShoppingPage';
import type { ShoppingItem, ShoppingList } from './types';

/** PIANO.md §4.13 (D6): no offline mode; the last list stays readable, changes are off. */

const BANNER = 'Sei offline: le modifiche non sono disponibili.';

function item(key: string, label: string, section: 'check' | 'buy'): ShoppingItem {
  return {
    key,
    label,
    name_en: null,
    ingredient_id: key,
    aisle: 'produce',
    section,
    quantity: [],
    needed: [],
    prefill: null,
    uses: [],
    manual_ids: [],
    need_amount: null,
    units: ['g'],
    purchase: null,
  };
}

const LIST: ShoppingList = {
  check: [item('rice', 'riso', 'check')],
  aisles: [{ aisle: 'produce', items: [item('zucchini', 'zucchine', 'buy')] }],
  cart: [],
  bulk_purchase: true,
};

function json(body: unknown) {
  return new Response(JSON.stringify(body), { headers: { 'content-type': 'application/json' } });
}

function backend() {
  const settings = { household_size: 1, language: 'it', bring_list: null, bring_available: true };
  return vi
    .spyOn(globalThis, 'fetch')
    .mockImplementation(async (input) => json(String(input) === '/api/settings' ? settings : LIST));
}

function changeButtons(): HTMLElement[] {
  return [
    screen.getByRole('button', { name: 'Comprato: Zucchine' }),
    screen.getByRole('button', { name: "Ce l'ho" }),
    screen.getByRole('button', { name: 'Da comprare' }),
    screen.getByRole('button', { name: 'Aggiungi' }),
    screen.getByRole('button', { name: 'Ho fatto la spesa' }),
    screen.getByRole('button', { name: 'Reparti' }),
    screen.getByRole('button', { name: 'Invia a Bring!' }),
  ];
}

function setBrowserOnline(online: boolean) {
  vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(online);
  act(() => {
    window.dispatchEvent(new Event(online ? 'online' : 'offline'));
  });
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('the shopping list without network', () => {
  it('stays readable with a notice and every change disabled until the network is back', async () => {
    backend();
    renderUi(<ShoppingPage />);
    await screen.findByText('Zucchine');
    await screen.findByRole('button', { name: 'Invia a Bring!' });
    expect(screen.queryByText(BANNER)).not.toBeInTheDocument();

    setBrowserOnline(false);

    expect(screen.getByText(BANNER)).toBeVisible();
    expect(screen.getByText('Zucchine')).toBeVisible();
    expect(screen.getByText('Riso')).toBeVisible();
    for (const button of changeButtons()) expect(button).toBeDisabled();
    expect(screen.getByRole('textbox', { name: 'Aggiungi alla lista' })).toBeDisabled();

    setBrowserOnline(true);

    await waitFor(() => expect(screen.queryByText(BANNER)).not.toBeInTheDocument());
    for (const button of changeButtons()) expect(button).toBeEnabled();
  });

  it('says so also when the server cannot be reached while the browser thinks it is online', async () => {
    const fetchMock = backend();
    renderUi(<ShoppingPage />);
    await screen.findByText('Zucchine');

    // The LAN server is gone (no HTTP answer at all); a reconnection reads the list again.
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'));
    setBrowserOnline(false);
    setBrowserOnline(true);

    expect(await screen.findByText(BANNER)).toBeVisible();
    expect(screen.getByText('Zucchine')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Comprato: Zucchine' })).toBeDisabled();
  });
});
