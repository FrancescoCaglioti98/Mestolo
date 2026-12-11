import { BookOpen, CalendarDays, House, Refrigerator, ShoppingCart, type LucideIcon } from 'lucide-react';

export type SectionId = 'today' | 'plan' | 'recipes' | 'shopping' | 'pantry';

export interface NavSection {
  id: SectionId;
  /** Route of the section (owned by `features/<id>/routes.tsx`). */
  path: string;
  icon: LucideIcon;
}

/**
 * The five sections (PIANO.md §5.1), in display order: bottom bar on phones, sidebar on
 * computers. Labels are `common:nav.<id>`. The settings are a menu of the bar, not a
 * section (`features/settings/SettingsMenu.tsx`).
 */
export const NAV_SECTIONS: readonly NavSection[] = [
  { id: 'today', path: '/', icon: House },
  { id: 'plan', path: '/plan', icon: CalendarDays },
  { id: 'recipes', path: '/recipes', icon: BookOpen },
  { id: 'shopping', path: '/shopping', icon: ShoppingCart },
  { id: 'pantry', path: '/pantry', icon: Refrigerator },
];
