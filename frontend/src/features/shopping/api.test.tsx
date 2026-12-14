import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { queryKeys } from '../../lib/queryKeys';
import {
  shoppingKeys,
  useAddManual,
  useAnswerCheck,
  useBulkPurchase,
  useMoveItem,
  useRemoveManual,
  useReorderAisles,
  useTick,
  useUndoTick,
  useUpdatePurchase,
} from './api';
import type { ShoppingList } from './types';

const TODAY = '2027-10-05';
const LIST: ShoppingList = { check: [], aisles: [], cart: [], bulk_purchase: true };

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } });
}

/** A client with one cached query for every kitchen area and one outside the kitchen. */
function seeded() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const keys = {
    list: shoppingKeys.list(TODAY),
    plan: [...queryKeys.plan, 'week', TODAY],
    home: [...queryKeys.today, TODAY],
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

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

const CASES = [
  {
    name: 'tick',
    hook: useTick,
    input: { key: 'zucchini' },
    request: ['POST', `/api/shopping/cart?today=${TODAY}`, { key: 'zucchini' }],
  },
  {
    name: 'change the bought quantity',
    hook: useUpdatePurchase,
    input: { cartId: 3, quantity: { amount: 2, unit: 'pack' } },
    request: ['PATCH', `/api/shopping/cart/3?today=${TODAY}`, { quantity: { amount: 2, unit: 'pack' } }],
  },
  { name: 'undo', hook: useUndoTick, input: 3, request: ['DELETE', `/api/shopping/cart/3?today=${TODAY}`, undefined] },
  {
    name: 'Ho fatto la spesa',
    hook: useBulkPurchase,
    input: ['zucchini', 'rice'],
    request: [
      'POST',
      `/api/shopping/bulk-purchase?today=${TODAY}`,
      { items: [{ key: 'zucchini' }, { key: 'rice' }] },
    ],
  },
  {
    name: 'Controlla',
    hook: useAnswerCheck,
    input: { key: 'rice', answer: 'have' },
    request: ['POST', `/api/shopping/check?today=${TODAY}`, { key: 'rice', answer: 'have' }],
  },
  {
    name: 'manual item',
    hook: useAddManual,
    input: 'detersivo',
    request: ['POST', `/api/shopping/manual?today=${TODAY}`, { label: 'detersivo' }],
  },
  {
    name: 'remove a manual item',
    hook: useRemoveManual,
    input: 9,
    request: ['DELETE', `/api/shopping/manual/9?today=${TODAY}`, undefined],
  },
  {
    name: 'move to another aisle',
    hook: useMoveItem,
    input: { key: 'zucchini', aisle: 'frozen' },
    request: ['PUT', `/api/shopping/aisle-overrides?today=${TODAY}`, { key: 'zucchini', aisle: 'frozen' }],
  },
] as const;

describe('shopping mutations and the cache rule (shopping → plan, pantry, home, recipes)', () => {
  for (const { name, hook, input, request } of CASES) {
    it(`${name}: sends the client's day, shows the new list, invalidates every kitchen query`, async () => {
      vi.useFakeTimers({ toFake: ['Date'], now: new Date(2027, 9, 5, 18) });
      const answer = { ...LIST, check: [] as ShoppingList['check'], bulk_purchase: false };
      const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json(answer));
      const { client, keys, wrapper } = seeded();
      const { result } = renderHook(() => (hook as () => { mutateAsync: (i: unknown) => Promise<unknown> })(), {
        wrapper,
      });

      await act(() => result.current.mutateAsync(input));

      const [url, init] = fetch.mock.calls[0]!;
      const [method, path, body] = request;
      expect([init?.method, url]).toEqual([method, path]);
      expect(init?.body === undefined ? undefined : JSON.parse(init.body as string)).toEqual(body);
      expect(client.getQueryData(keys.list)).toEqual(answer);
      for (const key of [keys.plan, keys.home, keys.pantry, keys.recipe, keys.list]) {
        expect(client.getQueryState(key)?.isInvalidated, JSON.stringify(key)).toBe(true);
      }
      expect(client.getQueryState(keys.system)?.isInvalidated).toBe(false);
    });
  }

  it('the order of the aisles invalidates the list too', async () => {
    const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json({ aisles: ['dairy', 'produce'] }));
    const { client, keys, wrapper } = seeded();
    const { result } = renderHook(() => useReorderAisles(), { wrapper });
    await act(() => result.current.mutateAsync(['dairy', 'produce']));
    expect(fetch.mock.calls[0]![0]).toBe('/api/shopping/aisles');
    expect(client.getQueryData(shoppingKeys.aisles)).toEqual({ aisles: ['dairy', 'produce'] });
    expect(client.getQueryState(keys.list)?.isInvalidated).toBe(true);
    expect(client.getQueryState(keys.pantry)?.isInvalidated).toBe(true);
  });
});
