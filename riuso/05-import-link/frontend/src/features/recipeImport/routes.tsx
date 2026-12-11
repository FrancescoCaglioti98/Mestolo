import type { RouteObject } from 'react-router-dom';

import { ImportRecipePage } from './ImportRecipePage';

/** `/recipes/import` (a static segment: it wins over `/recipes/:recipeId`). */
export const routes: RouteObject[] = [{ path: '/recipes/import', element: <ImportRecipePage /> }];
