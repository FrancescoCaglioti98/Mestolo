import type { RouteObject } from 'react-router-dom';

import { PlaceholderPage } from '../../app/PlaceholderPage';

/** Placeholder of the section (T04): the task that builds it replaces the element. */
export const routes: RouteObject[] = [{ path: '/shopping', element: <PlaceholderPage section="shopping" /> }];
