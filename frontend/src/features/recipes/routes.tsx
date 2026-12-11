import type { RouteObject } from 'react-router-dom';

import { RecipeDetailPage } from './RecipeDetailPage';
import { RecipeEditorPage } from './RecipeEditorPage';
import { RecipeListPage } from './RecipeListPage';

/** The recipe book (T11, PIANO.md §4.1): list, recipe page, editor. */
export const routes: RouteObject[] = [
  { path: '/recipes', element: <RecipeListPage /> },
  { path: '/recipes/new', element: <RecipeEditorPage /> },
  { path: '/recipes/:id', element: <RecipeDetailPage /> },
  { path: '/recipes/:id/edit', element: <RecipeEditorPage /> },
];
