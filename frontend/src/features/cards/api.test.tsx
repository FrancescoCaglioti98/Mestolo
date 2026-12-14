import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { queryKeys } from '../../lib/queryKeys';
import { cardKeys, useCardDetails, useDismissCard, useFreshFinished, useVerdict } from './api';

const TODAY = '2027-11-02';
const SLOT = { slot_id: 31 };
const SESSION = { slot_id: null, session_id: 5 };

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    headers: { 'Content-Type': 'application/json' },
  });
}

/** A client with the cards and one query for every other kitchen area. */
function seeded() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  const keys = {
    cards: cardKeys.list(TODAY),
    plan: [...queryKeys.plan, 'week'],
    shopping: [...queryKeys.shopping, TODAY],
    pantry: [...queryKeys.pantry, 'page', TODAY],
    recipe: [...queryKeys.recipes, 'detail', 7],
    system: [...queryKeys.system, 'health'],
  };
  for (const key of Object.values(keys)) client.setQueryData(key, { cached: true });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return { client, keys, wrapper };
}

function sender<T>(mutation: { mutateAsync: (input: T) => Promise<unknown> }, input: T) {
  return () => mutation.mutateAsync(input);
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe('card mutations and the cache rule (cards → plan, shopping, pantry, home, recipes)', () => {
  /** Each case: a hook that returns "send the mutation". */
  const cases: [string, () => () => Promise<unknown>, string, string][] = [
    ['verdict', () => sender(useVerdict(SLOT), 'liked' as const), 'PUT', '/api/cards/31/verdict?today=2027-11-02'],
    ['details', () => sender(useCardDetails(SLOT), { stars: 4 }), 'PATCH', '/api/cards/31/details?today=2027-11-02'],
    [
      'fresh finished',
      () => sender(useFreshFinished(SLOT), { key: 'basil', finished: true }),
      'POST',
      '/api/cards/31/fresh/finished?today=2027-11-02&key=basil',
    ],
    [
      'fresh undone',
      () => sender(useFreshFinished(SLOT), { key: 'basil', finished: false }),
      'DELETE',
      '/api/cards/31/fresh/finished?today=2027-11-02&key=basil',
    ],
    ['dismiss', () => sender(useDismissCard(SLOT), undefined), 'POST', '/api/cards/31/dismiss?today=2027-11-02'],
    // The final card of a cooking outside the plan (T52): same answers, its own routes.
    [
      'verdict of a cooking outside the plan',
      () => sender(useVerdict(SESSION), 'liked' as const),
      'PUT',
      '/api/cooking/sessions/5/card/verdict?today=2027-11-02',
    ],
    [
      'fresh finished of a cooking outside the plan',
      () => sender(useFreshFinished(SESSION), { key: 'sage', finished: true }),
      'POST',
      '/api/cooking/sessions/5/card/fresh/finished?today=2027-11-02&key=sage',
    ],
  ];

  it.each(cases)('%s sends the client today and invalidates the whole kitchen', async (_, hook, method, url) => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date(2027, 10, 2, 12) });
    const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json({}));
    const { client, keys, wrapper } = seeded();
    const { result } = renderHook(hook, { wrapper });

    await act(() => result.current());

    const [called, init] = fetch.mock.calls[0]!;
    expect(called).toBe(url);
    expect(init?.method).toBe(method);
    for (const key of [keys.cards, keys.plan, keys.shopping, keys.pantry, keys.recipe]) {
      expect(client.getQueryState(key)?.isInvalidated, JSON.stringify(key)).toBe(true);
    }
    expect(client.getQueryState(keys.system)?.isInvalidated).toBe(false);
  });
});
