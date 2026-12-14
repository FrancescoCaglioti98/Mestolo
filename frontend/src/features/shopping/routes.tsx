import type { RouteObject } from 'react-router-dom';

import { ShoppingPage } from './ShoppingPage';

/** The shopping list (T41, PIANO.md §4.6, §4.7). */
export const routes: RouteObject[] = [{ path: '/shopping', element: <ShoppingPage /> }];
