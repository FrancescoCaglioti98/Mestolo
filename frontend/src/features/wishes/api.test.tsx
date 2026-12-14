import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { queryKeys } from '../../lib/queryKeys';
import { usePutWishes, wishesKeys } from './api';
import type { WeekWishes } from './types';

const TODAY = '2027-09-07';
const MONDAY = '2027-09-06';

const EMPTY: WeekWishes = { week_start: MONDAY, tags: [], words: [], ingredients: [], from_pantry: [] };

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } });
}

function seeded() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const keys = {
    wishes: wishesKeys.week(TODAY, MONDAY),
    home: [...queryKeys.today, TODAY],
    shopping: [...queryKeys.shopping, TODAY],
    pantry: [...queryKeys.pantry, 'products'],
    recipes: [...queryKeys.recipes, 'list'],
    system: [...queryKeys.system, 'health'],
  };
  for (const key of Object.values(keys)) client.setQueryData(key, { cached: true });
  client.setQueryData(keys.wishes, EMPTY);
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return { client, keys, wrapper };
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe('wishes mutation and the cache rule', () => {
  it('sends the whole state, shows the answer and invalidates every kitchen query', async () => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date(2027, 8, 7, 12) });
    const next: WeekWishes = {
      ...EMPTY,
      tags: ['pesce'],
      words: ['al forno'],
      ingredients: [
        { key: 'zucchini', ingredient_id: 'zucchini', text: '', name_it: 'zucchina', name_en: 'zucchini' },
        { key: 'erbette', ingredient_id: null, text: 'Erbette', name_it: 'Erbette', name_en: 'Erbette' },
      ],
    };
    const saved = { ...next, from_pantry: [] };
    const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json(saved));
    const { client, keys, wrapper } = seeded();
    const { result } = renderHook(() => usePutWishes(MONDAY), { wrapper });

    await act(() => result.current.mutateAsync(next));

    const [url, init] = fetch.mock.calls[0]!;
    expect(String(url)).toBe(`/api/wishes?today=${TODAY}&week=${MONDAY}`);
    expect(init).toMatchObject({
      method: 'PUT',
      body: JSON.stringify({
        tags: ['pesce'],
        words: ['al forno'],
        ingredients: [{ ingredient_id: 'zucchini' }, { text: 'Erbette' }],
      }),
    });
    for (const key of [keys.wishes, keys.home, keys.shopping, keys.pantry, keys.recipes]) {
      expect(client.getQueryState(key)?.isInvalidated, JSON.stringify(key)).toBe(true);
    }
    expect(client.getQueryState(keys.system)?.isInvalidated).toBe(false);
    expect(client.getQueryData<WeekWishes>(keys.wishes)).toEqual(saved);
  });

  it('shows the change at once and goes back on an error', async () => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date(2027, 8, 7, 12) });
    let fail: (reason: unknown) => void = () => undefined;
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => new Promise<Response>((_resolve, reject) => (fail = reject)));
    const { client, keys, wrapper } = seeded();
    const { result } = renderHook(() => usePutWishes(MONDAY), { wrapper });

    act(() => result.current.mutate({ ...EMPTY, tags: ['pesce'] }));
    await waitFor(() => expect(client.getQueryData<WeekWishes>(keys.wishes)?.tags).toEqual(['pesce']));
    act(() => fail(new TypeError('offline')));
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(client.getQueryData<WeekWishes>(keys.wishes)).toEqual(EMPTY);
  });
});
