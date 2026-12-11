import { QueryClient, QueryObserver } from '@tanstack/react-query';
import { describe, expect, it, vi } from 'vitest';

import { invalidateCompatibility, queryKeys } from './queryKeys';

function seededClient() {
  const client = new QueryClient();
  const keys = {
    recipeList: [...queryKeys.recipes, 'list', { people: [1, 2] }],
    recipeDetail: [...queryKeys.recipes, 'detail', 7],
    plan: [...queryKeys.plan, '2026-12-07'],
    today: [...queryKeys.today, '2026-12-09'],
    shopping: [...queryKeys.shopping, '2026-12-07'],
    pantry: [...queryKeys.pantry, 'items'],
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
});

describe('invalidateCompatibility', () => {
  it('invalidates recipes, plan, today and shopping (every key under those prefixes)', async () => {
    const { client, keys } = seededClient();
    await invalidateCompatibility(client);
    for (const key of [keys.recipeList, keys.recipeDetail, keys.plan, keys.today, keys.shopping]) {
      expect(client.getQueryState(key)?.isInvalidated, JSON.stringify(key)).toBe(true);
    }
  });

  it('leaves queries that do not show a compatibility untouched', async () => {
    const { client, keys } = seededClient();
    await invalidateCompatibility(client);
    expect(client.getQueryState(keys.pantry)?.isInvalidated).toBe(false);
    expect(client.getQueryState(keys.system)?.isInvalidated).toBe(false);
  });

  it('refetches active compatibility queries', async () => {
    const client = new QueryClient();
    let calls = 0;
    const observer = new QueryObserver(client, {
      queryKey: [...queryKeys.recipes, 'list'],
      queryFn: () => ++calls,
    });
    const unsubscribe = observer.subscribe(() => undefined);
    await vi.waitFor(() => expect(observer.getCurrentResult().isSuccess).toBe(true));
    expect(calls).toBe(1);
    await invalidateCompatibility(client);
    expect(calls).toBe(2);
    unsubscribe();
  });
});
