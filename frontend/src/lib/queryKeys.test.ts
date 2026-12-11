import { QueryClient, QueryObserver } from '@tanstack/react-query';
import { describe, expect, it, vi } from 'vitest';

import { invalidateKitchen, queryKeys } from './queryKeys';

function seededClient() {
  const client = new QueryClient();
  const keys = {
    recipeList: [...queryKeys.recipes, 'list', { q: 'zucchine' }],
    recipeDetail: [...queryKeys.recipes, 'detail', 7],
    plan: [...queryKeys.plan, '2026-12-07'],
    today: [...queryKeys.today, '2026-12-09'],
    shopping: [...queryKeys.shopping, '2026-12-07'],
    pantry: [...queryKeys.pantry, 'products'],
    system: [...queryKeys.system, 'health'],
  };
  for (const key of Object.values(keys)) client.setQueryData(key, { cached: true });
  return { client, keys };
}

describe('queryKeys', () => {
  it('defines the feature prefixes of PIANO.md §2', () => {
    expect(queryKeys.recipes).toEqual(['recipes']);
    expect(queryKeys.plan).toEqual(['plan']);
    expect(queryKeys.today).toEqual(['today']);
    expect(queryKeys.shopping).toEqual(['shopping']);
    expect(queryKeys.pantry).toEqual(['pantry']);
  });

  it('has distinct prefixes', () => {
    const prefixes = Object.values(queryKeys).map(([prefix]) => prefix);
    expect(new Set(prefixes).size).toBe(prefixes.length);
  });
});

describe('invalidateKitchen', () => {
  it('invalidates plan, shopping, pantry, today and recipes (every key under those prefixes)', async () => {
    const { client, keys } = seededClient();
    await invalidateKitchen(client);
    for (const key of [keys.recipeList, keys.recipeDetail, keys.plan, keys.today, keys.shopping, keys.pantry]) {
      expect(client.getQueryState(key)?.isInvalidated, JSON.stringify(key)).toBe(true);
    }
  });

  it('leaves queries outside the kitchen untouched', async () => {
    const { client, keys } = seededClient();
    await invalidateKitchen(client);
    expect(client.getQueryState(keys.system)?.isInvalidated).toBe(false);
  });

  it('refetches the active kitchen queries before resolving', async () => {
    const client = new QueryClient();
    let calls = 0;
    const observer = new QueryObserver(client, {
      queryKey: [...queryKeys.shopping, '2026-12-14'],
      queryFn: () => ++calls,
    });
    const unsubscribe = observer.subscribe(() => undefined);
    await vi.waitFor(() => expect(observer.getCurrentResult().isSuccess).toBe(true));
    expect(calls).toBe(1);
    await invalidateKitchen(client);
    expect(calls).toBe(2);
    unsubscribe();
  });
});
