import { describe, expect, it, vi } from 'vitest';

import { ApiError, apiSend } from './api';

describe('apiSend', () => {
  it('sends JSON with the method and returns the JSON answer', async () => {
    const fetchMock = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValue(new Response('{"ok":true}', { headers: { 'content-type': 'application/json' } }));
    await expect(apiSend('PATCH', '/settings', { values: { a: 1 } })).resolves.toEqual({ ok: true });
    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe('/api/settings');
    expect(init?.method).toBe('PATCH');
    expect(init?.body).toBe('{"values":{"a":1}}');
    expect(new Headers(init?.headers).get('content-type')).toBe('application/json');
    expect(new Headers(init?.headers).get('accept')).toBe('application/json');
  });

  it('throws ApiError with status and JSON body on an error answer', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response('{"detail":{"code":"x"}}', { status: 422, headers: { 'content-type': 'application/json' } }),
    );
    const error: unknown = await apiSend('PATCH', '/settings', {}).catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(422);
    expect((error as ApiError).body).toEqual({ detail: { code: 'x' } });
  });
});
