import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, screen, waitFor, within } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '../../lib/i18n';
import { queryKeys } from '../../lib/queryKeys';
import { renderUi } from '../../test/render';
import { homeKeys, useAddStockToList, useAnswerQuestion } from './api';
import { TodayPage } from './TodayPage';
import type { HomeData } from './types';

const t = (key: string, options: Record<string, unknown> = {}) => i18n.t(key, options);

/** Wednesday 7 June 2028 (week of Monday 5 June). */
const NOW = new Date(2028, 5, 7, 12);

const EMPTY: HomeData = { meals: [], questions: [], expiring: [], proposal_week: '2028-06-05', stock: [] };

const FULL: HomeData = {
  meals: [
    {
      slot_id: 31,
      meal: 'lunch',
      kind: 'recipe',
      recipe: { id: 12, title: 'Risotto', photo_url: null, deleted: false },
      can_cook: true,
    },
    {
      slot_id: 32,
      meal: 'dinner',
      kind: 'leftover',
      recipe: { id: 9, title: 'Lasagne', photo_url: null, deleted: false },
      can_cook: false,
    },
  ],
  questions: [
    { item_key: 'rice', name_it: 'riso', name_en: 'rice', reason: 'needed_soon' },
    { item_key: 'coffee', name_it: 'caffè', name_en: 'coffee', reason: 'rhythm_due' },
  ],
  expiring: [{ item_key: 'mozzarella', name_it: 'mozzarella', name_en: 'mozzarella', expires_on: '2028-06-08' }],
  proposal_week: '2028-06-12',
  stock: [
    { item_key: 'salt', name_it: 'sale', name_en: 'salt', last_purchase_on: null, in_list: false },
    { item_key: 'oil', name_it: 'olio', name_en: 'oil', last_purchase_on: '2028-05-20', in_list: true },
  ],
};

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } });
}

function serve(home: HomeData) {
  return vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const url = String(input);
    if (url.startsWith('/api/home?')) return json(home);
    if (url.startsWith('/api/cards?')) return json({ cards: [] });
    throw new TypeError(`unexpected ${url}`);
  });
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: NOW });
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe('TodayPage', () => {
  it('on the first launch shows no empty section and no question, only the way to the plan', async () => {
    const fetch = serve(EMPTY);
    renderUi(<TodayPage />);
    expect(await screen.findByRole('heading', { level: 2, name: t('today:empty.title') })).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith('/api/home?today=2028-06-07', expect.anything());
    const headings = screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent);
    expect(headings).toEqual([t('today:empty.title')]);
    expect(screen.queryAllByRole('group')).toEqual([]);
    expect(screen.getByRole('link', { name: t('today:empty.plan') })).toHaveAttribute('href', '/plan');
  });

  it('shows the sections in the order of PIANO.md §4.9, with the stocks collapsed', async () => {
    serve(FULL);
    const { user } = renderUi(<TodayPage />);
    await screen.findByRole('heading', { level: 2, name: t('today:meals.title') });
    expect(screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual([
      t('today:meals.title'),
      t('today:questions.title'),
      t('today:expiring.title'),
    ]);
    expect(screen.queryByRole('heading', { name: t('today:empty.title') })).toBeNull();

    // "Cucina ora" only on the recipe meal, with its slot.
    const cook = screen.getAllByRole('link', { name: /Cucina ora/ });
    expect(cook.map((link) => link.getAttribute('href'))).toEqual(['/cook/12?slot=31']);

    // Two questions, three one-tap answers each.
    const rice = screen.getByRole('group', { name: t('today:questions.label', { name: 'Riso' }) });
    expect(within(rice).getAllByRole('button').map((b) => b.textContent)).toEqual([
      t('today:questions.answer.enough'),
      t('today:questions.answer.running_low'),
      t('today:questions.answer.finished'),
    ]);

    // Expiring tomorrow; Proponimi opens the week chosen by the server (not this one).
    expect(screen.getByText(t('today:expiring.when_tomorrow'))).toBeInTheDocument();
    expect(screen.getByRole('link', { name: t('today:expiring.propose') })).toHaveAttribute(
      'href',
      '/plan?week=2028-06-12',
    );

    // The stocks: one row, opened with a tap; "aggiungi alla spesa" only if not in the list.
    const row = screen.getByRole('button', { name: t('today:stock.row', { count: 2 }) });
    expect(row).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByRole('button', { name: /Aggiungi alla spesa/ })).toBeNull();
    await user.click(row);
    expect(screen.getAllByRole('button', { name: /Aggiungi alla spesa/ })).toHaveLength(1);
    expect(screen.getByText(t('today:stock.inList'))).toBeInTheDocument();
  });

  it('opens the plan of this week when the server says so', async () => {
    serve({ ...FULL, proposal_week: '2028-06-05' });
    renderUi(<TodayPage />);
    await waitFor(() =>
      expect(screen.getByRole('link', { name: t('today:expiring.propose') })).toHaveAttribute('href', '/plan'),
    );
  });
});

describe('home answers and the cache rule', () => {
  function seeded() {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const keys = [
      homeKeys.day('2028-06-07'),
      [...queryKeys.plan, 'week'],
      [...queryKeys.shopping, 'list'],
      [...queryKeys.pantry, 'page'],
      [...queryKeys.recipes, 'list'],
    ];
    for (const key of keys) client.setQueryData(key, { cached: true });
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
    return { client, keys, wrapper };
  }

  async function send(mutate: () => Promise<unknown>, client: QueryClient, keys: readonly (readonly unknown[])[]) {
    await act(mutate);
    for (const queryKey of keys) {
      expect(client.getQueryState(queryKey)?.isInvalidated, JSON.stringify(queryKey)).toBe(true);
    }
  }

  function sent(fetch: ReturnType<typeof vi.spyOn>) {
    const [url, init] = fetch.mock.calls[0] as [string, RequestInit];
    return { url, method: init.method, body: JSON.parse(String(init.body)) as unknown };
  }

  it('an urgent question is a pantry event with source "question" and invalidates the kitchen', async () => {
    const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json({}));
    const { client, keys, wrapper } = seeded();
    const { result } = renderHook(() => useAnswerQuestion(), { wrapper });
    await send(() => result.current.mutateAsync({ key: 'rice', answer: 'finished' }), client, keys);
    expect(sent(fetch)).toEqual({
      url: '/api/pantry/product/events?today=2028-06-07&key=rice',
      method: 'POST',
      body: { type: 'finished', source: 'question' },
    });
  });

  it('"aggiungi alla spesa" is a running_low event and invalidates the kitchen', async () => {
    const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json({}));
    const { client, keys, wrapper } = seeded();
    const { result } = renderHook(() => useAddStockToList(), { wrapper });
    await send(() => result.current.mutateAsync('salt'), client, keys);
    expect(sent(fetch)).toEqual({
      url: '/api/pantry/product/events?today=2028-06-07&key=salt',
      method: 'POST',
      body: { type: 'running_low' },
    });
  });
});
