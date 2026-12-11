import type { RouteObject } from 'react-router-dom';

/**
 * Feature routes are collected automatically: each `src/features/<feature>/routes.tsx`
 * exports `routes: RouteObject[]`. Adding a feature never requires editing this file.
 */
export interface FeatureRoutesModule {
  routes: RouteObject[];
}

const ROUTES_PATH = /\/features\/([^/]+)\/routes\.tsx$/;

/** Flatten the routes of every feature module, ordered by feature name. */
export function collectRoutes(modules: Record<string, unknown>): RouteObject[] {
  return Object.entries(modules)
    .filter(([path]) => ROUTES_PATH.test(path))
    .sort(([a], [b]) => a.localeCompare(b))
    .flatMap(([path, mod]) => {
      const routes = (mod as Partial<FeatureRoutesModule>).routes;
      if (!Array.isArray(routes)) {
        throw new Error(`${path} must export "routes: RouteObject[]"`);
      }
      return routes;
    });
}

export const featureRoutes = collectRoutes(
  import.meta.glob('../features/*/routes.tsx', { eager: true }),
);
