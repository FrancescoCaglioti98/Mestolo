import type { RouteObject } from 'react-router-dom';

import { CookingPage } from './CookingPage';
import { FinishedPage } from './FinishedPage';

/** Cooking mode (T52, PIANO.md §4.10): full screen, outside the app shell. */
export const routes: RouteObject[] = [
  { path: '/cook/:id', element: <CookingPage />, handle: { fullscreen: true } },
  { path: '/cook/:id/done', element: <FinishedPage />, handle: { fullscreen: true } },
];
