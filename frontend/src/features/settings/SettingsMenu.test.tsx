import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { Button, ToastProvider } from '../../components/ui';
import i18n from '../../lib/i18n';
import { queryKeys } from '../../lib/queryKeys';
import type { Settings } from './api';
import { SettingsMenu } from './SettingsMenu';

const BRING_LISTS = [
  { id: 'list-home', name: 'Casa' },
  { id: 'list-work', name: 'Ufficio' },
];
const SAVED: Settings = { household_size: 2, language: 'it', bring_list: null, bring_available: false };

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
}

/**
 * A fake backend for `/api/settings` that keeps what PATCH sends. `failPatch` answers
 * 400 to every PATCH. Returns the PATCH bodies received.
 */
function fakeBackend(
  initial: Settings,
  { failPatch = false, bringLists = BRING_LISTS as typeof BRING_LISTS | 'unreachable' } = {},
) {
  let current = { ...initial };
  const patches: unknown[] = [];
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input, init) => {
    if (String(input) === '/api/bring/lists') {
      if (bringLists === 'unreachable') {
        return json({ detail: { code: 'bring_failed', params: { reason: 'network' } } }, 502);
      }
      return json({ lists: bringLists });
    }
    expect(String(input)).toBe('/api/settings');
    if (init?.method === 'PATCH') {
      const body = JSON.parse(String(init.body)) as Partial<Settings>;
      patches.push(body);
      if (failPatch) return json({ detail: { code: 'invalid_setting', params: { key: 'x' } } }, 400);
      current = { ...current, ...body };
    }
    return json(current);
  });
  return patches;
}

function renderMenu() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  // A kitchen query in the cache, to see that a change invalidates it (invalidateKitchen).
  queryClient.setQueryData([...queryKeys.plan, '2027-02-01'], { slots: [] });
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <SettingsMenu trigger={<Button>Apri le impostazioni</Button>} />
      </ToastProvider>
    </QueryClientProvider>,
  );
  const open = async () => {
    await user.click(screen.getByRole('button', { name: 'Apri le impostazioni' }));
    const sheet = screen.getByRole('dialog', { name: 'Impostazioni' });
    await within(sheet).findByText('2 persone');
    return sheet;
  };
  return { user, open, queryClient };
}

afterEach(async () => {
  await i18n.changeLanguage('it');
  localStorage.clear();
});

describe('SettingsMenu', () => {
  it('shows the saved settings and no Bring! row without credentials', async () => {
    fakeBackend(SAVED);
    const { open } = renderMenu();
    const sheet = await open();
    expect(within(sheet).getByRole('group', { name: 'Persone di casa' })).toHaveTextContent('2 persone');
    expect(within(sheet).getByRole('button', { name: 'Italiano' })).toHaveAttribute('aria-pressed', 'true');
    expect(within(sheet).getByRole('button', { name: 'English' })).toHaveAttribute('aria-pressed', 'false');
    expect(within(sheet).queryByLabelText('Lista di Bring!')).not.toBeInTheDocument();
  });

  it('saves the household size at once and invalidates the kitchen queries', async () => {
    const patches = fakeBackend(SAVED);
    const { user, open, queryClient } = renderMenu();
    const sheet = await open();
    await user.click(within(sheet).getByRole('button', { name: 'Una persona in più' }));
    expect(within(sheet).getByText('3 persone')).toBeInTheDocument();
    await waitFor(() => expect(patches).toEqual([{ household_size: 3 }]));
    await waitFor(() =>
      expect(queryClient.getQueryState([...queryKeys.plan, '2027-02-01'])?.isInvalidated).toBe(true),
    );
  });

  it('keeps every quick tap of the stepper', async () => {
    const patches = fakeBackend(SAVED);
    const { user, open } = renderMenu();
    const sheet = await open();
    const more = within(sheet).getByRole('button', { name: 'Una persona in più' });
    await user.click(more);
    await user.click(more);
    await user.click(more);
    expect(within(sheet).getByText('5 persone')).toBeInTheDocument();
    await waitFor(() => expect(patches).toHaveLength(3));
    await waitFor(() => expect(within(sheet).getByText('5 persone')).toBeInTheDocument());
  });

  it('switches the interface language and saves it', async () => {
    const patches = fakeBackend(SAVED);
    const { user, open } = renderMenu();
    const sheet = await open();
    await user.click(within(sheet).getByRole('button', { name: 'English' }));
    await waitFor(() => expect(i18n.language).toBe('en'));
    expect(screen.getByRole('dialog', { name: 'Settings' })).toBeInTheDocument();
    expect(within(sheet).getByRole('button', { name: 'English' })).toHaveAttribute('aria-pressed', 'true');
    await waitFor(() => expect(patches).toEqual([{ language: 'en' }]));
    expect(localStorage.getItem('mestolo.language')).toBe('en');
  });

  it('puts the value back and says so when the server refuses the change', async () => {
    fakeBackend(SAVED, { failPatch: true });
    const { user, open } = renderMenu();
    const sheet = await open();
    await user.click(within(sheet).getByRole('button', { name: 'English' }));
    expect(await screen.findAllByText('Impostazione non salvata. Riprova.')).not.toHaveLength(0);
    expect(i18n.language).toBe('it');
    expect(within(sheet).getByRole('button', { name: 'Italiano' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('shows the Bring! lists of the account only with credentials and saves the one tapped', async () => {
    const patches = fakeBackend({ ...SAVED, bring_available: true, bring_list: 'casa' });
    const { user, open } = renderMenu();
    const sheet = await open();
    const lists = within(sheet).getByRole('group', { name: 'Lista di Bring!' });
    // A name typed before T43 still points to its list.
    expect(await within(lists).findByRole('button', { name: 'Casa' })).toHaveAttribute('aria-pressed', 'true');
    await user.click(within(lists).getByRole('button', { name: 'Ufficio' }));
    await waitFor(() => expect(patches).toEqual([{ bring_list: 'list-work' }]));
    expect(within(lists).getByRole('button', { name: 'Ufficio' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('says when Bring! cannot be reached and the other settings keep working', async () => {
    const patches = fakeBackend({ ...SAVED, bring_available: true }, { bringLists: 'unreachable' });
    const { user, open } = renderMenu();
    const sheet = await open();
    expect(await within(sheet).findByRole('alert')).toHaveTextContent(/^Bring! non risponde/);
    await user.click(within(sheet).getByRole('button', { name: 'English' }));
    await waitFor(() => expect(patches).toEqual([{ language: 'en' }]));
  });
});
