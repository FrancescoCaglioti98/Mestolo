import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { queryKeys } from '../../lib/queryKeys';
import { planKeys, usePatchSlot, usePutLeftovers, useRepeatWeek } from './api';
import type { Slot, Week } from './types';

const TODAY = '2026-12-15';

function slot(extra: Partial<Slot> = {}): Slot {
  return {
    id: 31,
    date: '2026-12-15',
    meal: 'dinner',
    kind: 'empty',
    recipe: null,
    people: 1,
    guest_names: [],
    servings: 1,
    skipped: false,
    cooked_at: null,
    done: false,
    can_skip: false,
    leftovers: null,
    leftover_of: null,
    leftover_issue: null,
    draft_recipe_id: null,
    draft_reasons: [],
    ...extra,
  };
}

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } });
}

/** A client with a cached week and one query for every other kitchen area (home included). */
function seeded() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const keys = {
    week: planKeys.week(TODAY, '2026-12-14'),
    home: [...queryKeys.today, TODAY],
    shopping: [...queryKeys.shopping, TODAY],
    pantry: [...queryKeys.pantry, 'products'],
    recipe: [...queryKeys.recipes, 'detail', 7],
    system: [...queryKeys.system, 'health'],
  };
  for (const key of Object.values(keys)) client.setQueryData(key, { cached: true });
  client.setQueryData<Week>(keys.week, { week_start: '2026-12-14', slots: [slot()] });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  return { client, keys, wrapper };
}

function expectKitchenInvalidated(client: QueryClient, keys: ReturnType<typeof seeded>['keys']) {
  for (const key of [keys.week, keys.home, keys.shopping, keys.pantry, keys.recipe]) {
    expect(client.getQueryState(key)?.isInvalidated, JSON.stringify(key)).toBe(true);
  }
  expect(client.getQueryState(keys.system)?.isInvalidated).toBe(false);
}

afterEach(() => {
  vi.restoreAllMocks();
  vi.useRealTimers();
});

describe('plan mutations and the cache rule (plan → home, shopping, pantry, recipes)', () => {
  it('a change of a slot invalidates the home queries and shows the answer in the cached week', async () => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date(2026, 11, 15, 12) });
    const planned = slot({ kind: 'recipe', people: 4, servings: 4 });
    const fetch = vi.spyOn(globalThis, 'fetch').mockResolvedValue(json({ slot: planned, flagged_leftovers: [] }));
    const { client, keys, wrapper } = seeded();
    const { result } = renderHook(() => usePatchSlot(), { wrapper });

    await act(() => result.current.mutateAsync({ id: 31, changes: { recipe_id: 7, people: 4 } }));

    const [url, init] = fetch.mock.calls[0]!;
    expect(String(url)).toBe(`/api/plan/slots/31?today=${TODAY}`);
    expect(init).toMatchObject({ method: 'PATCH', body: JSON.stringify({ recipe_id: 7, people: 4 }) });
    expect(client.getQueryData<Week>(keys.week)?.slots[0]).toMatchObject({ kind: 'recipe', people: 4 });
    expectKitchenInvalidated(client, keys);
  });

  it('shows people and servings at once, before the server answers, and goes back on an error', async () => {
    let fail: (reason: unknown) => void = () => undefined;
    vi.spyOn(globalThis, 'fetch').mockImplementation(
      () => new Promise<Response>((_resolve, reject) => (fail = reject)),
    );
    const { client, keys, wrapper } = seeded();
    const { result } = renderHook(() => usePatchSlot(), { wrapper });

    act(() => result.current.mutate({ id: 31, changes: { people: 3 } }));
    await waitFor(() =>
      expect(client.getQueryData<Week>(keys.week)?.slots[0]).toMatchObject({ people: 3, servings: 3 }),
    );
    act(() => fail(new TypeError('offline')));
    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(client.getQueryData<Week>(keys.week)?.slots[0]).toMatchObject({ people: 1, servings: 1 });
    expectKitchenInvalidated(client, keys);
  });

  it('"Metti negli avanzi" and "Ripeti una settimana" invalidate the home too', async () => {
    const origin = slot({ id: 30, kind: 'recipe' });
    const leftover = slot({ id: 31, kind: 'leftover' });
    vi.spyOn(globalThis, 'fetch').mockImplementation((input) =>
      Promise.resolve(
        String(input).startsWith('/api/plan/repeat')
          ? json({ copied: 1, leftovers_copied: 0, week: { week_start: '2026-12-14', slots: [leftover] } })
          : json({ slot: leftover, origin }),
      ),
    );
    for (const run of [
      (wrapper: (props: { children: ReactNode }) => ReactNode) => {
        const { result } = renderHook(() => usePutLeftovers(), { wrapper });
        return async () => {
          await result.current.mutateAsync({ originId: 30 });
        };
      },
      (wrapper: (props: { children: ReactNode }) => ReactNode) => {
        const { result } = renderHook(() => useRepeatWeek(), { wrapper });
        return async () => {
          await result.current.mutateAsync({ sourceWeek: '2026-12-07', targetWeek: '2026-12-14' });
        };
      },
    ]) {
      const { client, keys, wrapper } = seeded();
      const mutate = run(wrapper);
      await act(mutate);
      expect(client.getQueryData<Week>(keys.week)?.slots[0]?.kind).toBe('leftover');
      expectKitchenInvalidated(client, keys);
    }
  });
});
