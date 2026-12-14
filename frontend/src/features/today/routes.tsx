import type { RouteObject } from 'react-router-dom';

import { TodayPage } from './TodayPage';

/** "Oggi": provisional page with the meal cards (T50); the home is T51's (PIANO.md §4.9). */
export const routes: RouteObject[] = [{ path: '/', element: <TodayPage /> }];
