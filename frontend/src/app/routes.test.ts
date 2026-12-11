import type { RouteObject } from 'react-router-dom';
import { describe, expect, it } from 'vitest';

import { buildRoutes } from './router';
import { collectRoutes } from './routes';

const paths = (routes: RouteObject[] | undefined) => (routes ?? []).map((r) => r.path);

describe('collectRoutes', () => {
  it('flattens the routes exported by every features/<name>/routes.tsx', () => {
    const routes = collectRoutes({
      '../features/b/routes.tsx': { routes: [{ path: '/b' }] },
      '../features/a/routes.tsx': { routes: [{ path: '/a' }, { path: '/a/:id' }] },
      '../features/a/other.tsx': { routes: [{ path: '/ignored' }] },
    });
    expect(routes.map((r) => r.path)).toEqual(['/a', '/a/:id', '/b']);
  });

  it('rejects a routes module without a routes array', () => {
    expect(() => collectRoutes({ '../features/broken/routes.tsx': {} })).toThrow(/broken/);
  });
});

describe('buildRoutes', () => {
  it('mounts the feature routes inside the layout, after the start page and before the catch-all', () => {
    const [layout, ...rest] = buildRoutes([{ path: '/a' }, { path: '/b' }]);
    expect(layout?.path).toBeUndefined();
    expect(layout?.element).toBeTruthy();
    expect(paths(layout?.children)).toEqual(['/', '/a', '/b', '*']);
    expect(rest).toEqual([]);
  });

  it('drops the start page when a feature owns /', () => {
    const home: RouteObject = { path: '/' };
    const [layout] = buildRoutes([home, { path: '/a' }]);
    expect(layout?.children).toEqual([home, { path: '/a' }, expect.objectContaining({ path: '*' })]);
  });

  it('mounts fullscreen routes outside the layout', () => {
    const cooking: RouteObject = { path: '/cook/:id', handle: { fullscreen: true } };
    const [layout, ...rest] = buildRoutes([{ path: '/a' }, cooking]);
    expect(paths(layout?.children)).toEqual(['/', '/a', '*']);
    expect(rest).toEqual([cooking]);
  });
});
