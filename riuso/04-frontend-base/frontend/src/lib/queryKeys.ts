import type { QueryClient, QueryKey } from '@tanstack/react-query';

/**
 * TanStack Query keys (PIANO.md §2, "Chiavi delle query del frontend").
 *
 * Keys are hierarchical and always start with a feature prefix defined here,
 * e.g. `[...queryKeys.recipes, 'list', filters]` or `[...queryKeys.plan, weekStart]`.
 * A feature that needs a new prefix adds it to this object; never write a
 * prefix as a string literal elsewhere.
 */
export const queryKeys = {
  recipes: ['recipes'],
  plan: ['plan'],
  today: ['today'],
  shopping: ['shopping'],
  pantry: ['pantry'],
  system: ['system'],
  settings: ['settings'],
  ai: ['ai'],
  people: ['people'],
  ingredients: ['ingredients'],
  /** Custom ingredients and aliases (T15). */
  mapping: ['mapping'],
} as const satisfies Record<string, readonly [string]>;

/**
 * Prefixes whose data shows a compatibility (recipe list and detail, plan,
 * home "Oggi", shopping list).
 */
export const COMPATIBILITY_PREFIXES: readonly QueryKey[] = [
  queryKeys.recipes,
  queryKeys.plan,
  queryKeys.today,
  queryKeys.shopping,
];

/**
 * Invalidate every query that shows a compatibility.
 *
 * **Every** mutation that can change a compatibility (people, recipe lines,
 * aliases, custom ingredients, products linked to lines) must call this, not
 * only invalidate its own queries: in the prototype forgetting it showed
 * "Compatibile" after an allergy had been added.
 */
export async function invalidateCompatibility(queryClient: QueryClient): Promise<void> {
  await Promise.all(
    COMPATIBILITY_PREFIXES.map((queryKey) => queryClient.invalidateQueries({ queryKey })),
  );
}
