import {
  BookOpen,
  CalendarDays,
  House,
  Refrigerator,
  Settings,
  ShoppingCart,
  Users,
  type LucideIcon,
} from 'lucide-react';

export type SectionId = 'today' | 'plan' | 'recipes' | 'shopping' | 'pantry' | 'people' | 'settings';

export interface NavSection {
  id: SectionId;
  /** Route of the section (owned by `features/<id>/routes.tsx`). */
  path: string;
  icon: LucideIcon;
  /**
   * `primary`: bottom bar on phones and top of the sidebar on desktop;
   * `secondary`: in the menu on phones, bottom of the sidebar on desktop (PIANO §5).
   */
  placement: 'primary' | 'secondary';
}

/** The app sections, in display order. Labels are `common:nav.<id>`. */
export const NAV_SECTIONS: readonly NavSection[] = [
  { id: 'today', path: '/', icon: House, placement: 'primary' },
  { id: 'plan', path: '/plan', icon: CalendarDays, placement: 'primary' },
  { id: 'recipes', path: '/recipes', icon: BookOpen, placement: 'primary' },
  { id: 'shopping', path: '/shopping', icon: ShoppingCart, placement: 'primary' },
  { id: 'pantry', path: '/pantry', icon: Refrigerator, placement: 'primary' },
  { id: 'people', path: '/people', icon: Users, placement: 'secondary' },
  { id: 'settings', path: '/settings', icon: Settings, placement: 'secondary' },
];

export const PRIMARY_SECTIONS = NAV_SECTIONS.filter((section) => section.placement === 'primary');
export const SECONDARY_SECTIONS = NAV_SECTIONS.filter((section) => section.placement === 'secondary');
