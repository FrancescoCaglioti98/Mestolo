import type { RouteObject } from 'react-router-dom';

import { DesignPage } from './DesignPage';

/** Internal reference page of the design system: not in the navigation, open it by address. */
export const routes: RouteObject[] = [{ path: '/design', element: <DesignPage /> }];
