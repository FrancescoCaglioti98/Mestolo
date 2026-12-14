import type { RouteObject } from 'react-router-dom';

import { TodayPage } from './TodayPage';

/** The home "Oggi" (T51, PIANO.md §4.9). */
export const routes: RouteObject[] = [{ path: '/', element: <TodayPage /> }];
