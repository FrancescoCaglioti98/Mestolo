import { screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { renderUi } from '../../test/render';
import type { Settings } from '../settings/api';
import { ShoppingPage } from '../shopping/ShoppingPage';
import type { ShoppingItem, ShoppingList } from '../shopping/types';

const ONE_WAY = 'Ciò che spunti in Bring! non torna in Mestolo: per aggiornare la dispensa usa «Ho fatto la spesa».';

function item(key: string, label: string, section: 'check' | 'buy', quantity: ShoppingItem['quantity']): ShoppingItem {
  return {
    key,
    label,
    name_en: null,
    ingredient_id: key,
    aisle: 'produce',
    section,
    quantity,
    needed: quantity,
    prefill: null,
    uses: [],
    manual_ids: [],
    need_amount: null,
    units: ['g'],
    purchase: null,
  };
}

const ABOUT_600_G = [
  {
    kind: 'about' as const,
    display: { amount: 600, unit: 'g', whole: 600, fraction: null, exact: null },
    package_size: null,
  },
];
const LIST: ShoppingList = {
  check: [item('salt', 'sale', 'check', [])],
  aisles: [{ aisle: 'produce', items: [item('zucchini', 'zucchine', 'buy', ABOUT_600_G)] }],
  cart: [],
  bulk_purchase: true,
};
const SETTINGS: Settings = { household_size: 1, language: 'it', bring_list: 'list-home', bring_available: true };

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
}

/** A backend for the shopping page; `send` answers `POST /api/bring/send`. Returns the requests. */
function fakeBackend({ settings = SETTINGS, send = () => json({ sent: 2, list: { id: 'list-home', name: 'Casa' } }) } = {}) {
  const requests: { method: string; url: string; body: unknown }[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    const url = String(input);
    const method = init?.method ?? 'GET';
    requests.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : undefined });
    if (url === '/api/settings') return json(settings);
    if (url.startsWith('/api/shopping?')) return json(LIST);
    if (url.startsWith('/api/bring/send?')) return send();
    return json({ detail: 'Not Found' }, 404);
  });
  return requests;
}

async function renderPage() {
  const result = renderUi(<ShoppingPage />);
  await screen.findByText('Zucchine');
  return result;
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe('Invia a Bring!', () => {
  it('is not there without the Bring! credentials (nor its line)', async () => {
    const requests = fakeBackend({ settings: { ...SETTINGS, bring_available: false } });
    await renderPage();
    await waitFor(() => expect(requests.some((r) => r.url === '/api/settings')).toBe(true));
    expect(screen.queryByRole('button', { name: 'Invia a Bring!' })).not.toBeInTheDocument();
    expect(screen.queryByText(ONE_WAY)).not.toBeInTheDocument();
  });

  it('sends the items to buy and the unanswered "Controlla" ones, with the line under the button', async () => {
    const requests = fakeBackend();
    const { user } = await renderPage();
    const button = await screen.findByRole('button', { name: 'Invia a Bring!' });
    expect(screen.getByText(ONE_WAY)).toBeVisible();

    await user.click(button);

    expect(await screen.findByText('2 voci inviate a Bring! (Casa)')).toBeInTheDocument();
    const sent = requests.filter((r) => r.method === 'POST');
    expect(sent).toHaveLength(1);
    expect(sent[0]!.url).toMatch(/^\/api\/bring\/send\?today=\d{4}-\d{2}-\d{2}$/);
    expect(sent[0]!.body).toEqual({
      items: [
        { key: 'salt', name: 'Sale', spec: '' },
        { key: 'zucchini', name: 'Zucchine', spec: 'circa 600 g' },
      ],
    });
  });

  it.each([
    ['network', 'Bring! non risponde: controlla la connessione e riprova. La lista in Mestolo non è cambiata.'],
    ['auth', "Bring! ha rifiutato l'accesso: controlla BRING_EMAIL e BRING_PASSWORD sul server. La lista in Mestolo non è cambiata."],
    ['response', 'Bring! ha risposto in modo inatteso: riprova più tardi. La lista in Mestolo non è cambiata.'],
  ])('shows a clear message on a %s error and the list keeps working', async (reason, message) => {
    const requests = fakeBackend({
      send: () => json({ detail: { code: 'bring_failed', params: { reason } } }, 502),
    });
    const { user } = await renderPage();
    await user.click(await screen.findByRole('button', { name: 'Invia a Bring!' }));

    expect(await screen.findByText(message)).toBeInTheDocument();
    // Nothing else was written, the list is still on the screen and can be ticked.
    expect(requests.filter((r) => r.method !== 'GET').map((r) => r.url)).toEqual([
      expect.stringMatching(/^\/api\/bring\/send\?/),
    ]);
    const list = screen.getByRole('list', { name: 'Da comprare: Frutta e verdura' });
    expect(within(list).getByRole('button', { name: 'Comprato: Zucchine' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Invia a Bring!' })).toBeEnabled();
  });

  it('asks to choose a list when the account has more than one and none is chosen', async () => {
    fakeBackend({ send: () => json({ detail: { code: 'bring_list_not_chosen' } }, 400) });
    const { user } = await renderPage();
    await user.click(await screen.findByRole('button', { name: 'Invia a Bring!' }));
    expect(await screen.findByText('Scegli la lista di Bring! nelle impostazioni.')).toBeInTheDocument();
  });
});
