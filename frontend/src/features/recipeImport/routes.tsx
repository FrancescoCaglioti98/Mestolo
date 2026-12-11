import type { RouteObject } from 'react-router-dom';

import { ImportRecipePage } from './ImportRecipePage';

/** The import from a link (T12, PIANO.md §4.2). */
export const routes: RouteObject[] = [{ path: '/recipes/import', element: <ImportRecipePage /> }];
