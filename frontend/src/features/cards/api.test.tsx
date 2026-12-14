import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { queryKeys } from '../../lib/queryKeys';
import { cardKeys, useCardDetails, useDismissCard, useFreshFinished, useVerdict } from './api';

const TODAY = '2027-11-02';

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
    ['verdict', () => sender(useVerdict(31), 'liked' as const), 'PUT', '/api/cards/31/verdict?today=2027-11-02'],
    ['details', () => sender(useCardDetails(31), { stars: 4 }), 'PATCH', '/api/cards/31/details?today=2027-11-02'],
    [
      'fresh finished',
      () => sender(useFreshFinished(31), { key: 'basil', finished: true }),
      'POST',
      '/api/cards/31/fresh/finished?today=2027-11-02&key=basil',
    ],
    [
      'fresh undone',
      () => sender(useFreshFinished(31), { key: 'basil', finished: false }),
      'DELETE',
      '/api/cards/31/fresh/finished?today=2027-11-02&key=basil',
    ],
    ['dismiss', () => sender(useDismissCard(31), undefined), 'POST', '/api/cards/31/dismiss?today=2027-11-02'],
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
