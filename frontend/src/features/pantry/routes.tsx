import type { RouteObject } from 'react-router-dom';

import { PantryPage } from './PantryPage';

/** The pantry (T31, PIANO.md §4.8). */
export const routes: RouteObject[] = [{ path: '/pantry', element: <PantryPage /> }];
