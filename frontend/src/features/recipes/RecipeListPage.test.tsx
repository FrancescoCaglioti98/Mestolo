import { act, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '../../lib/i18n';
import { renderApp } from '../../test/render';

const TART = { id: 1, title: 'Torta di zucchine', category: 'main_course' };
const SALAD = { id: 2, title: 'Insalata lampo', category: 'side_dish' };

function summary(recipe: typeof TART) {
  return { ...recipe, total_min: null, photo_url: null, is_favorite: false, to_try: false };
}

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), { headers: { 'Content-Type': 'application/json' } });
}

/** A fake `/api/recipes`: the search `q` keeps the recipes whose title contains it. */
function fakeBackend(input: RequestInfo | URL): Promise<Response> {
  const url = new URL(String(input), 'http://test');
  if (url.pathname === '/api/recipes/categories') return Promise.resolve(json({ items: [] }));
  if (url.pathname === '/api/recipes') {
    const q = (url.searchParams.get('q') ?? '').toLowerCase();
    const items = [TART, SALAD].filter((recipe) => recipe.title.toLowerCase().includes(q)).map(summary);
    return Promise.resolve(json({ items }));
  }
  return Promise.reject(new TypeError(`no fake for ${url.pathname}`));
}

const searchBox = () => screen.getByRole('searchbox', { name: i18n.t('recipes:search.label') });
const results = () => screen.getByRole('list', { name: i18n.t('recipes:list.results') });

/** The "Ricette" link of the bottom bar (jsdom ignores CSS: it is the `fixed` navigation). */
function recipesNavLink() {
  const nav = screen
    .getAllByRole('navigation', { name: i18n.t('common:shell.mainNav') })
    .find((element) => element.classList.contains('fixed'))!;
  return within(nav).getByRole('link', { name: i18n.t('common:nav.recipes') });
}

async function expectAllRecipes() {
  await waitFor(() => expect(within(results()).getAllByRole('link')).toHaveLength(2));
}

async function expectOnlyTart() {
  await waitFor(() => expect(within(results()).getAllByRole('link')).toHaveLength(1));
  expect(within(results()).getByRole('link')).toHaveTextContent(TART.title);
}

beforeEach(() => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(fakeBackend);
});

describe('RecipeListPage search field and URL', () => {
  it('follows the URL when "Ricette" is tapped, and searches again for the same word', async () => {
    const { user, router } = renderApp('/recipes');
    await expectAllRecipes();

    await user.type(searchBox(), 'zucchine');
    await waitFor(() => expect(router.state.location.search).toBe('?q=zucchine'));
    await expectOnlyTart();

    await user.click(recipesNavLink());
    expect(router.state.location.search).toBe('');
    expect(searchBox()).toHaveValue('');
    await expectAllRecipes();

    await user.type(searchBox(), 'zucchine');
    await waitFor(() => expect(router.state.location.search).toBe('?q=zucchine'));
    await expectOnlyTart();
  });

  it('follows the browser history (back and forward)', async () => {
    const { user, router } = renderApp('/recipes');
    await user.type(searchBox(), 'zucchine');
    await waitFor(() => expect(router.state.location.search).toBe('?q=zucchine'));
    await user.click(recipesNavLink());
    expect(searchBox()).toHaveValue('');

    await act(() => router.navigate(-1));
    expect(router.state.location.search).toBe('?q=zucchine');
    expect(searchBox()).toHaveValue('zucchine');
    await expectOnlyTart();

    await act(() => router.navigate(1));
    expect(router.state.location.search).toBe('');
    expect(searchBox()).toHaveValue('');
    await expectAllRecipes();
    // The debounced old value must not come back into the URL afterwards.
    await act(() => new Promise((resolve) => setTimeout(resolve, 400)));
    expect(router.state.location.search).toBe('');
    expect(searchBox()).toHaveValue('');
  });

  it('drops a search still being typed when "Ricette" is tapped', async () => {
    const { user, router } = renderApp('/recipes');
    await expectAllRecipes();
    await user.type(searchBox(), 'zuc');
    // Before the pause that sends the text to the URL.
    await user.click(recipesNavLink());
    expect(searchBox()).toHaveValue('');
    await act(() => new Promise((resolve) => setTimeout(resolve, 400)));
    expect(router.state.location.search).toBe('');
    expect(searchBox()).toHaveValue('');
  });

  it('keeps the text typed after a pause while the URL catches up', async () => {
    const { user, router } = renderApp('/recipes');
    await user.type(searchBox(), 'zucchin');
    await waitFor(() => expect(router.state.location.search).toBe('?q=zucchin'));
    await user.type(searchBox(), 'e');
    expect(searchBox()).toHaveValue('zucchine');
    await waitFor(() => expect(router.state.location.search).toBe('?q=zucchine'));
    expect(searchBox()).toHaveValue('zucchine');
  });
});
