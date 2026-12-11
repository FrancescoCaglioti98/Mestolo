import { createBrowserRouter, type RouteObject } from 'react-router-dom';

import { AppLayout } from './AppLayout';
import { NotFoundPage } from './NotFoundPage';
import { featureRoutes } from './routes';
import { StartPage } from './StartPage';

/**
 * Route `handle` understood by the layout. A feature route with
 * `handle: { fullscreen: true }` is mounted **outside** the layout (no
 * navigation), e.g. the cooking mode (T52).
 */
export interface ShellRouteHandle {
  fullscreen?: boolean;
}

function isFullscreen(route: RouteObject): boolean {
  return (route.handle as ShellRouteHandle | undefined)?.fullscreen === true;
}

function isHome(route: RouteObject): boolean {
  return route.path === '/' || route.index === true;
}

/**
 * The application routes: every feature route inside the layout (plus a
 * catch-all "not found" page), fullscreen routes next to it. Until a feature
 * owns `/` (the home "Oggi"), `/` shows the minimal start page.
 */
export function buildRoutes(routes: RouteObject[] = featureRoutes): RouteObject[] {
  const inLayout = routes.filter((route) => !isFullscreen(route));
  const start: RouteObject[] = inLayout.some(isHome) ? [] : [{ path: '/', element: <StartPage /> }];
  return [
    {
      element: <AppLayout />,
      children: [...start, ...inLayout, { path: '*', element: <NotFoundPage /> }],
    },
    ...routes.filter(isFullscreen),
  ];
}

export function createAppRouter() {
  return createBrowserRouter(buildRoutes());
}
