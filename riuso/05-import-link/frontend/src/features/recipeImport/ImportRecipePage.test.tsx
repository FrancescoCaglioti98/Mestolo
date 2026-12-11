import { screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ApiError } from '../../lib/api';
import { renderApp } from '../../test/render';
import { fakeRecipeServer, json, type FakeRecipeServer } from '../recipes/testServer';
import { resetWhoEatsForTests } from '../recipes/whoEatsStore';
import { formOfDraft, importProblem, sourceHost } from './api';
import type { ImportDraft } from './types';

afterEach(() => {
  vi.restoreAllMocks();
  sessionStorage.clear();
  resetWhoEatsForTests();
});

const DRAFT: ImportDraft = {
  source_url: 'https://www.ricette.example/lasagne.html',
  title: 'Lasagne alla bolognese',
  description: 'Un classico.',
  language: 'it',
  servings: 8,
  prep_min: 60,
  cook_min: null,
  tags: ['Primi piatti', 'forno'],
  image_url: 'https://www.ricette.example/foto.jpg',
  image_token: 'a'.repeat(32),
  image_preview_url: `/api/recipes/import/images/${'a'.repeat(32)}`,
  ingredients_text: '## Per il ragù\n300 g di carne macinata\n\\Arachidi:\n##\n500 g di sfoglia',
  steps_text: '## Ragù\nTritate la cipolla.',
  duplicates: [],
};

/** The recipe fake server plus `POST /api/recipes/import` and the photo of the import. */
function importServer(answer: () => Response): FakeRecipeServer {
  const server = fakeRecipeServer([]);
  const base = vi.mocked(globalThis.fetch).getMockImplementation()!;
  vi.mocked(globalThis.fetch).mockImplementation(async (input, init) => {
    const url = new URL(String(input), 'http://test');
    const method = init?.method ?? 'GET';
    if (url.pathname === '/api/recipes/import' && method === 'POST') {
      server.requests.push({ method, url: url.pathname, body: JSON.parse(String(init?.body)) as unknown });
      return answer();
    }
    const attach = /^\/api\/recipes\/(\d+)\/photo\/import$/.exec(url.pathname);
    if (attach && method === 'PUT') {
      server.requests.push({ method, url: url.pathname, body: JSON.parse(String(init?.body)) as unknown });
      return json({ photo_url: `/api/recipes/${attach[1]}/photo?v=2` });
    }
    if (url.pathname.startsWith('/api/recipes/import/images/')) return new Response(new Blob(['x']));
    return base(input, init);
  });
  return server;
}

describe('importProblem', () => {
  it('reads the codes of the server', () => {
    const failed = (detail: unknown, status = 422) => importProblem(new ApiError(status, { detail }));
    expect(failed({ code: 'invalid_url', params: { problem: 'scheme' } })).toEqual({ kind: 'invalid_url', problem: 'scheme' });
    expect(failed({ code: 'invalid_url', params: { problem: 'weird' } })).toEqual({ kind: 'invalid_url', problem: 'unknown' });
    expect(failed({ code: 'import_failed', params: { reason: 'http_status', status: 403 } })).toEqual({
      kind: 'import_failed',
      reason: 'http_status',
      status: 403,
    });
    expect(failed({ code: 'import_failed', params: { reason: 'new_reason' } })).toEqual({
      kind: 'import_failed',
      reason: 'unknown',
      status: null,
    });
    expect(failed({ code: 'import_failed' }, 500)).toEqual({ kind: 'unexpected' });
    expect(importProblem(new Error('offline'))).toEqual({ kind: 'unexpected' });
  });

  it('fills the editor with the draft and shows the host', () => {
    const form = formOfDraft(DRAFT);
    expect(form).toMatchObject({ title: 'Lasagne alla bolognese', servings: '8', prep_min: '60', cook_min: '' });
    expect(form.tags).toBe('Primi piatti, forno');
    expect(form.ingredients_text).toBe(DRAFT.ingredients_text);
    expect(sourceHost(DRAFT.source_url)).toBe('ricette.example');
    expect(sourceHost('not a url')).toBe('not a url');
  });
});

describe('import page', () => {
  it('shows the draft in the editor, saves it as a new recipe and attaches the image', async () => {
    const server = importServer(() => json({ ...DRAFT, duplicates: [{ id: 3, title: 'Lasagne di prima' }] }));
    const { user, router } = renderApp('/recipes/import');
    await user.type(screen.getByLabelText('Indirizzo della ricetta'), DRAFT.source_url);
    await user.click(screen.getByRole('button', { name: 'Importa' }));

    expect(await screen.findByText('Ricetta letta da ricette.example')).toBeInTheDocument();
    const duplicates = screen.getByRole('alert');
    expect(within(duplicates).getByRole('link', { name: 'Apri «Lasagne di prima»' })).toHaveAttribute('href', '/recipes/3');
    expect(screen.getByLabelText('Titolo')).toHaveValue('Lasagne alla bolognese');
    expect(screen.getByLabelText('Righe degli ingredienti')).toHaveValue(DRAFT.ingredients_text);
    expect(screen.getByRole('img', { name: 'Foto della ricetta presa dal sito' })).toHaveAttribute(
      'src',
      DRAFT.image_preview_url,
    );

    await user.click(screen.getByRole('button', { name: 'Salva ricetta' }));
    await waitFor(() => expect(router.state.location.pathname).toMatch(/^\/recipes\/\d+$/));
    const post = server.requests.find((r) => r.method === 'POST' && r.url === '/api/recipes');
    expect(post?.body).toMatchObject({
      title: 'Lasagne alla bolognese',
      source_type: 'url',
      source_url: DRAFT.source_url,
      image_url: DRAFT.image_url,
      ingredients_text: DRAFT.ingredients_text,
      steps_text: DRAFT.steps_text,
    });
    // Never a compatibility or a mapping in the body: the server computes them.
    expect(post?.body).not.toHaveProperty('compatibility');
    const attach = server.requests.find((r) => r.url.endsWith('/photo/import'));
    expect(attach?.body).toEqual({ token: DRAFT.image_token });
  });

  it("does not attach the website's photo when the user drops it", async () => {
    const server = importServer(() => json(DRAFT));
    const { user, router } = renderApp('/recipes/import');
    await user.type(screen.getByLabelText('Indirizzo della ricetta'), DRAFT.source_url);
    await user.click(screen.getByRole('button', { name: 'Importa' }));
    await user.click(await screen.findByRole('button', { name: 'Non usare la foto del sito' }));
    expect(screen.queryByRole('img', { name: 'Foto della ricetta presa dal sito' })).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Salva ricetta' }));
    await waitFor(() => expect(router.state.location.pathname).toMatch(/^\/recipes\/\d+$/));
    expect(server.requests.some((r) => r.url.endsWith('/photo/import'))).toBe(false);
  });

  it('proposes pasting the text when the page has no recipe', async () => {
    importServer(() => json({ detail: { code: 'import_failed', params: { reason: 'no_recipe' } } }, 422));
    const { user, router } = renderApp('/recipes/import');
    await user.type(screen.getByLabelText('Indirizzo della ricetta'), 'https://blog.example/articolo');
    await user.click(screen.getByRole('button', { name: 'Importa' }));
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('In questa pagina non ho trovato una ricetta leggibile.');
    await user.click(within(alert).getByRole('link', { name: 'Incolla il testo a mano' }));
    expect(router.state.location.pathname).toBe('/recipes/new');
  });

  it('shows the HTTP status of the website', async () => {
    importServer(() => json({ detail: { code: 'import_failed', params: { reason: 'http_status', status: 403 } } }, 422));
    const { user } = renderApp('/recipes/import');
    await user.type(screen.getByLabelText('Indirizzo della ricetta'), 'https://sito.example/r');
    await user.click(screen.getByRole('button', { name: 'Importa' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Il sito ha risposto con l\'errore 403.');
  });

  it('marks an invalid address on the field', async () => {
    importServer(() => json({ detail: { code: 'invalid_url', params: { problem: 'scheme' } } }, 422));
    const { user } = renderApp('/recipes/import');
    const field = screen.getByLabelText('Indirizzo della ricetta');
    await user.type(field, 'ftp://sito.example');
    await user.click(screen.getByRole('button', { name: 'Importa' }));
    expect(await screen.findByText("L'indirizzo deve iniziare con http:// o https://.")).toBeInTheDocument();
    expect(field).toHaveAttribute('aria-invalid', 'true');
  });

  it('is reachable from the recipe book', async () => {
    fakeRecipeServer([]);
    const { user, router } = renderApp('/recipes');
    const links = await screen.findAllByRole('link', { name: 'Importa da link' });
    await user.click(links[0]!);
    expect(router.state.location.pathname).toBe('/recipes/import');
    expect(screen.getByRole('heading', { level: 1, name: 'Importa da link' })).toBeInTheDocument();
  });
});
