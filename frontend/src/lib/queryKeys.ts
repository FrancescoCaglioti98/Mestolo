import type { QueryClient, QueryKey } from '@tanstack/react-query';

/**
 * TanStack Query keys (PIANO.md §2, "Architettura").
 *
 * Keys are hierarchical and always start with a feature prefix defined here,
 * e.g. `[...queryKeys.recipes, 'list', filters]` or `[...queryKeys.plan, weekStart]`.
 * A feature that needs a new prefix adds it to this object; never write a
 * prefix as a string literal elsewhere.
 */
export const queryKeys = {
  recipes: ['recipes'],
  plan: ['plan'],
  /** Home "Oggi". */
  today: ['today'],
  shopping: ['shopping'],
  pantry: ['pantry'],
  /** Settings of the menu in the navigation bar (`/api/settings`). */
  settings: ['settings'],
  /** Backend status (`/api/health`). */
  system: ['system'],
  /** Ingredient catalog (`/api/ingredients`): read-only, never changes while the app runs. */
  catalog: ['catalog'],
} as const satisfies Record<string, readonly [string]>;

/**
 * Prefixes of the kitchen data: plan, shopping list, pantry, home and recipes
 * depend on each other (the list follows the plan and the pantry, the pantry
 * follows the meals done, the home shows plan, cards and pantry questions,
 * the recipes show their statistics).
 */
export const KITCHEN_PREFIXES: readonly QueryKey[] = [
  queryKeys.plan,
  queryKeys.shopping,
  queryKeys.pantry,
  queryKeys.today,
  queryKeys.recipes,
];

/**
 * Invalidate every kitchen query (plan, shopping, pantry, today, recipes).
 *
 * **Every** mutation that changes the plan, recipes, pantry, shopping list or
 * meal cards must call this, not only invalidate its own queries (CLAUDE.md,
 * "Cache del frontend"): in the prototype forgetting it showed stale lists for
 * 30 seconds (LEZIONI.md §5).
 */
export async function invalidateKitchen(queryClient: QueryClient): Promise<void> {
  await Promise.all(KITCHEN_PREFIXES.map((queryKey) => queryClient.invalidateQueries({ queryKey })));
}
