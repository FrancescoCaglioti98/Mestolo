import type { RouteObject } from 'react-router-dom';

import { PlanPage } from './PlanPage';

/** The weekly plan (T21, PIANO.md §4.5); `?week=YYYY-MM-DD` shows another week. */
export const routes: RouteObject[] = [{ path: '/plan', element: <PlanPage /> }];
