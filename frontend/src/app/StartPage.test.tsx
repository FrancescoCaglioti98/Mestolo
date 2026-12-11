import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { renderApp } from '../test/render';

function answer(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } });
}

describe('start page', () => {
  it('shows the app name and that the backend answers /api/health', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(answer({ status: 'ok' }));
    renderApp('/');
    expect(screen.getByRole('heading', { level: 1, name: 'Mestolo' })).toBeInTheDocument();
    expect(await screen.findByText('Server raggiungibile')).toBeInTheDocument();
    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/health');
  });

  it('says when the backend does not answer', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(answer({ detail: 'down' }, 502));
    renderApp('/');
    expect(await screen.findByText('Server non raggiungibile')).toBeInTheDocument();
  });
});

describe('unknown paths', () => {
  it('show the not found page with a link back to the start', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(answer({ status: 'ok' }));
    const { user, router } = renderApp('/does-not-exist');
    expect(screen.getByRole('heading', { name: 'Pagina non trovata' })).toBeInTheDocument();
    await user.click(screen.getByRole('link', { name: "Torna all'inizio" }));
    expect(router.state.location.pathname).toBe('/');
  });
});
