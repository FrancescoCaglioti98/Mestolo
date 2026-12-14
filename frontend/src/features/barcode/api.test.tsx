import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { queryKeys } from '../../lib/queryKeys';
import { barcodeKeys, useAddByBarcode, useBarcodeLookup } from './api';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

function seeded() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const keys = {
    plan: [...queryKeys.plan, 'week'],
    shopping: [...queryKeys.shopping, '2028-02-07'],
    pantry: [...queryKeys.pantry, 'page', '2028-02-07'],
    today: [...queryKeys.today, 'home'],
    recipes: [...queryKeys.recipes, 'list'],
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

describe('barcode data', () => {
  it('adds with the client today and invalidates the whole kitchen', async () => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date(2028, 1, 7, 12) });
    const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json({ item_key: 'penne' }, 201));
    const { client, keys, wrapper } = seeded();
    const { result } = renderHook(() => useAddByBarcode(), { wrapper });

    await act(() =>
      result.current.mutateAsync({ code: '2000320000016', body: { ingredient_id: 'penne' } }),
    );

    const [url, init] = fetch.mock.calls[0]!;
    expect(url).toBe('/api/barcodes/2000320000016/pantry?today=2028-02-07');
    expect(init?.method).toBe('POST');
    expect(JSON.parse(init?.body as string)).toEqual({ ingredient_id: 'penne' });
    for (const key of [keys.plan, keys.shopping, keys.pantry, keys.today, keys.recipes]) {
      expect(client.getQueryState(key)?.isInvalidated, JSON.stringify(key)).toBe(true);
    }
    expect(client.getQueryState(keys.system)?.isInvalidated).toBe(false);
  });

  it('looks a code up and keeps the answer under the pantry prefix', async () => {
    const answer = { barcode: '2000320000016', status: 'found', name: 'Penne rigate', ingredient: null, quantity: null };
    const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json(answer));
    const { client, wrapper } = seeded();
    const { result } = renderHook(() => useBarcodeLookup(), { wrapper });

    await expect(result.current('2000320000016')).resolves.toEqual(answer);
    expect(fetch.mock.calls[0]![0]).toBe('/api/barcodes/2000320000016');
    expect(barcodeKeys.code('2000320000016').slice(0, 1)).toEqual(queryKeys.pantry);
    expect(client.getQueryData(barcodeKeys.code('2000320000016'))).toEqual(answer);
  });
});
