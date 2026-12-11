import { createBrowserRouter, type RouteObject } from 'react-router-dom';

import { AppShell } from './AppShell';
import { NotFoundPage } from './NotFoundPage';
import { featureRoutes } from './routes';

/**
 * Route `handle` understood by the shell. A feature route with
 * `handle: { fullscreen: true }` is mounted **outside** the shell (no
 * navigation bars), e.g. the cooking mode (T52).
 */
export interface ShellRouteHandle {
  fullscreen?: boolean;
}

function isFullscreen(route: RouteObject): boolean {
  return (route.handle as ShellRouteHandle | undefined)?.fullscreen === true;
}

/**
 * The application routes: every feature route inside the app shell (plus a
 * catch-all "not found" page), fullscreen routes next to it.
 */
export function buildRoutes(routes: RouteObject[] = featureRoutes): RouteObject[] {
  return [
    {
      element: <AppShell />,
      children: [...routes.filter((route) => !isFullscreen(route)), { path: '*', element: <NotFoundPage /> }],
    },
    ...routes.filter(isFullscreen),
  ];
}

export function createAppRouter() {
  return createBrowserRouter(buildRoutes());
}
