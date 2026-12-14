import { screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import i18n from '../../lib/i18n';
import { localToday } from '../../lib/today';
import { renderApp } from '../../test/render';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

const LOADED = { id: 1, title: 'Pasta e zucchine', category: 'first_course', total_min: 25, photo_url: null };

/** A fake backend whose recipe book fills up after `POST /api/demo`. */
function fakeBackend(answer: Response) {
  let loaded = false;
  const calls: string[] = [];
  const fetchMock = (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url = new URL(String(input), 'http://test');
    calls.push(`${init?.method ?? 'GET'} ${url.pathname}${url.search}`);
    if (url.pathname === '/api/demo') {
      loaded = answer.ok;
      return Promise.resolve(answer);
    }
    if (url.pathname === '/api/recipes/categories') return Promise.resolve(json({ items: [] }));
    if (url.pathname === '/api/recipes') {
      const items = loaded ? [{ ...LOADED, is_favorite: false, to_try: false }] : [];
      return Promise.resolve(json({ items }));
    }
    return Promise.reject(new TypeError(`no fake for ${url.pathname}`));
  };
  return { fetchMock, calls };
}

const button = () => screen.getByRole('button', { name: i18n.t('demo:load') });

afterEach(() => vi.restoreAllMocks());

describe('"Carica dati di esempio"', () => {
  it('is in the empty recipe book, loads the demo for the client day and shows the new recipes', async () => {
    const backend = fakeBackend(json({ recipes: 18, meals: 23, ratings: 5, pantry: 30 }));
    vi.spyOn(globalThis, 'fetch').mockImplementation(backend.fetchMock);
    const { user } = renderApp('/recipes');

    await user.click(await screen.findByRole('button', { name: i18n.t('demo:load') }));

    expect(backend.calls).toContain(`POST /api/demo?today=${localToday()}`);
    const list = await screen.findByRole('list', { name: i18n.t('recipes:list.results') });
    expect(within(list).getByRole('link')).toHaveTextContent(LOADED.title);
    expect(await screen.findByText(i18n.t('demo:done'))).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: i18n.t('demo:load') })).not.toBeInTheDocument();
  });

  it('says so when the load fails, and can be tapped again', async () => {
    const failure = json({ detail: { code: 'demo_failed', params: {} } }, 500);
    vi.spyOn(globalThis, 'fetch').mockImplementation(fakeBackend(failure).fetchMock);
    const { user } = renderApp('/recipes');

    await user.click(await screen.findByRole('button', { name: i18n.t('demo:load') }));

    expect(await screen.findByText(i18n.t('demo:failed'))).toBeInTheDocument();
    await waitFor(() => expect(button()).toBeEnabled());
  });
});
