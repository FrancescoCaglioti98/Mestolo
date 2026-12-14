/**
 * Data of the typical week (PIANO.md §5.3, step 12 of the acceptance test, T60), shared by
 * `typical-week.spec.ts` and `data-registry.ts` (pure module: no Playwright, no Node APIs).
 *
 * Two variants run on the backend with the fake Bring! account (its own database, so the
 * stocks and manual items of the specs on the main server never reach this list): without
 * Bring! ("Ho fatto la spesa" at the supermarket) and with Bring! ("Invia a Bring!", then
 * "Ho fatto la spesa" at home). The pantry is global, so the two variants use **different
 * products**: what one buys or answers never changes the other's list.
 *
 * Every recipe has one fresh product (never seen by the pantry: to buy, D3) and the same
 * six "q.b." lines (oil, pepper, spices: PIANO.md §4.6, D9). The pantry is "already started":
 * two of the six were bought long ago (low confidence), one a few days ago (enough), three
 * were never seen (D3). So "Controlla prima di uscire" has exactly five items whatever
 * recipes Proponimi picks: the five taps of §5.3.
 */

export type Category = 'first_course' | 'main_course' | 'single_course';

export interface WeekRecipe {
  readonly title: string;
  readonly category: Category;
  /** The fresh line ("300 g di spinaci"); its catalog id is `freshKey`. */
  readonly fresh: string;
  readonly freshKey: string;
}

export interface SharedLine {
  /** The "q.b." line of every recipe of the variant. */
  readonly line: string;
  readonly key: string;
  /**
   * The pantry before the week: bought `daysBefore` days before the Monday of the week (with
   * `amount` in the product unit), or never seen (`null`).
   */
  readonly bought: { readonly daysBefore: number; readonly amount: number; readonly unit: 'g' | 'ml' } | null;
  /** In "Controlla prima di uscire" on Monday, and the one-tap answer given there. */
  readonly check: 'have' | 'to_buy' | null;
}

export interface WeekVariant {
  readonly name: string;
  /** Sunday of the planning (the week before `monday`) and Monday of the planned week. */
  readonly sunday: string;
  readonly monday: string;
  readonly bring: boolean;
  readonly recipes: readonly WeekRecipe[];
  readonly shared: readonly SharedLine[];
}

const CATEGORIES: readonly Category[] = ['first_course', 'main_course', 'single_course'];

/**
 * 16 recipes: 14 meals plus the two "cambia" never need to repeat one, so the drafts are
 * always recipes of the variant (the recipe of `bring.spec.ts` lives in the same database).
 */
function recipes(variant: string, fresh: readonly (readonly [string, string])[]): WeekRecipe[] {
  return Array.from({ length: 16 }, (_, index) => {
    const [line, key] = fresh[index % fresh.length]!;
    const number = String(index + 1).padStart(2, '0');
    return {
      title: `E2E T60 ${variant}${number}`,
      category: CATEGORIES[index % CATEGORIES.length]!,
      fresh: line,
      freshKey: key,
    };
  });
}

export const WITHOUT_BRING: WeekVariant = {
  name: 'senza Bring!',
  sunday: '2028-11-05',
  monday: '2028-11-06',
  bring: false,
  recipes: recipes('A', [
    ['300 g di spinaci', 'spinach'],
    ['400 g di broccoli', 'broccoli'],
    ['300 g di asparagi', 'asparagus'],
    ['250 g di fagiolini', 'green_beans'],
    ['300 g di funghi', 'mushrooms'],
    ['400 g di cavolfiore', 'cauliflower'],
    ['2 porri', 'leek'],
    ['2 finocchi', 'fennel'],
  ]),
  shared: [
    { line: "olio extravergine d'oliva q.b.", key: 'olive_oil', bought: { daysBefore: 45, amount: 1000, unit: 'ml' }, check: 'have' },
    { line: 'noce moscata q.b.', key: 'nutmeg', bought: { daysBefore: 40, amount: 50, unit: 'g' }, check: 'have' },
    { line: 'pepe nero q.b.', key: 'black_pepper', bought: null, check: 'have' },
    { line: 'origano q.b.', key: 'oregano', bought: null, check: 'to_buy' },
    { line: 'alloro q.b.', key: 'bay_leaf', bought: null, check: 'to_buy' },
    { line: 'aceto di vino q.b.', key: 'wine_vinegar', bought: { daysBefore: 5, amount: 500, unit: 'ml' }, check: null },
  ],
};

export const WITH_BRING: WeekVariant = {
  name: 'con Bring!',
  sunday: '2028-12-03',
  monday: '2028-12-04',
  bring: true,
  recipes: recipes('B', [
    ['300 g di bietole', 'chard'],
    ['400 g di cavolo cappuccio', 'cabbage'],
    ['400 g di verza', 'savoy_cabbage'],
    ['300 g di cavolo nero', 'kale'],
    ['300 g di cavolini di bruxelles', 'brussels_sprouts'],
    ['400 g di cime di rapa', 'turnip_greens'],
    ['400 g di sedano rapa', 'celeriac'],
    ['300 g di barbabietola', 'beetroot'],
  ]),
  shared: [
    { line: 'olio di semi q.b.', key: 'seed_oil', bought: { daysBefore: 45, amount: 1000, unit: 'ml' }, check: 'have' },
    { line: 'cumino q.b.', key: 'cumin', bought: { daysBefore: 40, amount: 50, unit: 'g' }, check: 'have' },
    { line: 'pepe bianco q.b.', key: 'white_pepper', bought: null, check: 'have' },
    { line: 'paprika q.b.', key: 'paprika', bought: null, check: 'to_buy' },
    { line: 'curcuma q.b.', key: 'turmeric', bought: null, check: 'to_buy' },
    { line: 'aceto balsamico q.b.', key: 'balsamic_vinegar', bought: { daysBefore: 5, amount: 500, unit: 'ml' }, check: null },
  ],
};

export const VARIANTS: readonly WeekVariant[] = [WITHOUT_BRING, WITH_BRING];

/** Mondays of the weeks the spec plans in (the Sunday's week and the planned one). */
export function variantWeeks(variant: WeekVariant): string[] {
  const sunday = new Date(`${variant.sunday}T00:00:00Z`);
  const mondayBefore = new Date(sunday.getTime() - 6 * 86_400_000).toISOString().slice(0, 10);
  return [mondayBefore, variant.monday];
}

/** Recipe titles and products (catalog ids) of a variant: names of the spec (registry). */
export function variantNames(variant: WeekVariant): string[] {
  const fresh = [...new Set(variant.recipes.map((recipe) => recipe.freshKey))];
  return [...variant.recipes.map((recipe) => recipe.title), ...fresh, ...variant.shared.map((line) => line.key)];
}
