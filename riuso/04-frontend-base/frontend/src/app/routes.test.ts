import type { RouteObject } from 'react-router-dom';
import { describe, expect, it } from 'vitest';

import { NAV_SECTIONS } from './navigation';
import { buildRoutes } from './router';
import { collectRoutes, featureRoutes } from './routes';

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
  it('mounts the feature routes inside the shell, with the catch-all last', () => {
    const [shell, ...rest] = buildRoutes([{ path: '/a' }, { path: '/b' }]);
    expect(shell?.path).toBeUndefined();
    expect(shell?.element).toBeTruthy();
    expect(paths(shell?.children)).toEqual(['/a', '/b', '*']);
    expect(rest).toEqual([]);
  });

  it('mounts fullscreen routes outside the shell', () => {
    const cooking: RouteObject = { path: '/cook/:id', handle: { fullscreen: true } };
    const [shell, ...rest] = buildRoutes([{ path: '/a' }, cooking]);
    expect(paths(shell?.children)).toEqual(['/a', '*']);
    expect(rest).toEqual([cooking]);
  });
});

describe('application routes', () => {
  it('have a page for every navigation section, plus /design and /status', () => {
    const real = paths(featureRoutes);
    for (const section of NAV_SECTIONS) expect(real).toContain(section.path);
    expect(real).toContain('/design');
    expect(real).toContain('/status');
    expect(buildRoutes()[0]?.children?.at(-1)?.path).toBe('*');
  });
});
