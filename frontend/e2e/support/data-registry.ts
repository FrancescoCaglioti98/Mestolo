/**
 * Registry of the data owned by each E2E spec (PIANO.md §6, LEZIONI.md §5).
 *
 * The E2E tests share one database: in the v2 two specs that used the same weeks of
 * the plan broke each other. Every spec therefore declares here, by file name, the
 * weeks (Mondays, `YYYY-MM-DD`) and the names (recipes, guests, products, manual list
 * items, ...) it creates or changes; no week and no name may belong to two specs.
 *
 * - The global setup (`global-setup.ts`) refuses to start the run if a spec file is
 *   missing from the registry, if an entry names a spec that does not exist, or if
 *   two specs share a week or a name.
 * - A spec reads its own entry with the `specData` fixture of `test.ts`, and sets the
 *   browser clock inside one of its weeks with `setToday` (`clock.ts`).
 *
 * Pure module (no Playwright, no Node APIs): it is unit-tested with Vitest.
 */

import { VARIANTS, variantNames, variantWeeks } from './typical-week';

export interface SpecData {
  /** Mondays (`YYYY-MM-DD`) of the weeks the spec plans, shops or cooks in. */
  readonly weeks: readonly string[];
  /** Names the spec creates: recipe titles, guests, products, manual list items. */
  readonly names: readonly string[];
}

/**
 * One entry per `*.spec.ts` file of `frontend/e2e/` (key = path relative to `e2e/`).
 * Read-only specs declare empty lists. Pick weeks far from the others (e.g. one
 * month per feature) so a spec can move its clock by a few days without overlapping.
 */
export const DATA_REGISTRY: Readonly<Record<string, SpecData>> = {
  'smoke.spec.ts': { weeks: [], names: [] },
  'network-isolation.spec.ts': { weeks: [], names: [] },
  'harness.spec.ts': { weeks: ['2027-01-04'], names: [] },
  'shell.spec.ts': { weeks: [], names: [] },
  // T11: recipe titles, the tags and the alias "zucchinette" (it applies to every recipe).
  'recipes.spec.ts': {
    weeks: [],
    names: [
      'E2E T11 Torta di zucchine a strati',
      'E2E T11 Insalata lampo',
      'E2E T11 Arrosto della domenica',
      'e2e-t11',
      'torte salate',
      'zucchinette',
    ],
  },
  // T12: the recipe imported from the GialloZafferano fixture page and its tags.
  // FIX-22: the recipe imported from the Budget Bytes fixture page and its tags.
  'recipe-import.spec.ts': {
    weeks: [],
    names: [
      'Lasagne alla bolognese',
      'primi piatti',
      'forno',
      'One Pot Chili Mac',
      'chili mac',
      'one pot',
      'main course',
      'american',
    ],
  },
  // T21: the plan weeks (past week to repeat, the shown week, the next one, "Aggiungi al
  // piano", the computer drag), the recipe titles and the guest names (they become
  // suggestions of every slot sheet).
  'plan.spec.ts': {
    weeks: ['2027-02-22', '2027-03-01', '2027-03-08', '2027-03-15', '2027-03-22'],
    names: [
      'E2E T21 Lasagne al forno',
      'E2E T21 Minestrone',
      'E2E T21 Polpette al sugo',
      'E2E T21 Risotto alla zucca',
      'Ospite Ada',
      'Ospite Bruno',
    ],
  },
  // T31: the pantry is global, so its products are names of this spec (catalog ids too).
  'pantry.spec.ts': {
    weeks: ['2027-05-03', '2027-05-10'],
    names: ['E2E T31 Risotto della dispensa', 'mozzarella', 'coffee', 'rice', 'salt'],
  },
  // Wave-6 verifier: plan "Saltato" -> pantry with client-side navigation.
  'verify-ondata6.spec.ts': { weeks: ['2027-06-07'], names: ['E2E V6 Focaccia della verifica', 'flour'] },
  // Wave-8 verifier: no "Invia a Bring!" on the Spesa page of an instance without credentials.
  'verify-ondata8.spec.ts': {
    weeks: ['2028-05-01'],
    names: ['E2E V8 Minestra senza Bring', 'E2E V8 radice della verifica'],
  },
  // FIX-12 (D11): a recipe edited after its meal does not raise the pantry estimate.
  'pantry-dose.spec.ts': { weeks: ['2027-07-05'], names: ['E2E FIX-12 Insalata di quinoa', 'quinoa'] },
  // FIX-20: the pantry shows its estimate rounded down (broth 425 ml, 0.3 of a star anise).
  'pantry-rounding.spec.ts': { weeks: ['2028-10-09'], names: ['vegetable_broth', 'star_anise'] },
  // T23: the wishes of two weeks, the recipes of the tag chip, the tag and the pantry product.
  'wishes.spec.ts': {
    weeks: ['2027-09-06', '2027-09-13'],
    names: [
      'E2E T23 Orata al forno',
      'E2E T23 Spigola al sale',
      'E2E T23 Branzino in crosta',
      'e2e-t23-mare',
      'E2E T23 Burrata',
    ],
  },
  // FIX-21: one week of wishes, a side dish with 14 tags used once each (13 fillers + the one
  // chosen beyond the twelfth chip, `wishes-tags.spec.ts`).
  'wishes-tags.spec.ts': {
    weeks: ['2028-09-04'],
    names: [
      'E2E FIX-21 Contorno dai mille tag',
      ...Array.from({ length: 13 }, (_, index) => `zz-fix21-${String(index + 1).padStart(2, '0')}`),
      'zz-fix21-voglia',
    ],
  },
  // FIX-23: one week of wishes and three side dishes sharing the 20 tags of a rich recipe
  // book (`wishes-compact.spec.ts`; the recipes are deleted after the test).
  'wishes-compact.spec.ts': {
    weeks: ['2028-11-13'],
    names: [
      'E2E FIX-23 Contorno ricco uno',
      'E2E FIX-23 Contorno ricco due',
      'E2E FIX-23 Contorno ricco tre',
      'a base di pesce',
      'al cartoccio',
      'antispreco',
      'cena veloce',
      'comfort',
      'cucina di casa',
      'della nonna',
      'domenica',
      'estate',
      'inverno',
      'leggero',
      'legumi',
      'per ospiti',
      'piatto unico',
      'senza cottura',
      'speziato',
      'street food',
      'vegetariano',
      'veloce',
      'verdure',
    ],
  },
  // T41: the weeks of the list (steps 5, 6, 7), the recipes, the manual item and the
  // products the list ticks or answers (the pantry is global: catalog ids and texts).
  'shopping.spec.ts': {
    weeks: ['2027-10-04', '2027-10-11', '2027-10-18'],
    names: [
      'E2E T41 Melanzane ripiene',
      'E2E T41 Zuppa di legumi',
      'E2E T41 Peperonata',
      'E2E T41 erbette di campo',
      'E2E T41 detersivo',
      'eggplant',
      'lentils',
      'chickpeas',
      'beans',
      'spelt',
      'barley',
      'bell_pepper',
      'carrot',
    ],
  },
  // FIX-19: a tap right after a tick reaches the cart row (the recipe, the two ticked
  // products and the unrecognized lines that make the list longer than the screen).
  'shopping-cart.spec.ts': {
    weeks: ['2028-08-07'],
    names: [
      'E2E FIX19 Insalata del carrello',
      'artichoke',
      'cucumber',
      ...Array.from('abcdefghijkl', (letter) => `E2E FIX19 voce ${letter}`),
    ],
  },
  // T50: the meal cards of Monday 2027-11-01 (dinner 👍 + marjoram finished, lunch ignored).
  'cards.spec.ts': {
    weeks: ['2027-11-01'],
    names: ['E2E T50 Lasagne della card', 'E2E T50 Frittata dimenticata', 'marjoram', 'dill'],
  },
  // T52: cooking mode (a planned dinner cooked for 4 → final card; timers after a reload;
  // a "Cucina ora" outside the plan, abandoned then finished).
  'cooking.spec.ts': {
    weeks: ['2028-04-03', '2028-04-10', '2028-04-17'],
    names: ['E2E T52 Couscous ai porcini', 'E2E T52 Uova sode', 'E2E T52 Tabbouleh di bulgur', 'couscous', 'porcini', 'bulgur'],
  },
  // T25: Proponimi (accept all, one tap and "Scarta", computer drag), the recipes, the tag of
  // the week's wish and the unrecognized line that shows up in the shopping list.
  'proposals.spec.ts': {
    weeks: ['2028-01-03', '2028-01-10', '2028-01-17'],
    names: [
      'E2E T25 Minestra del giovedì',
      'E2E T25 Orzotto ai funghi',
      'E2E T25 Frittata di erbe',
      'E2E T25 Pasta fredda',
      'E2E T25 Polenta e spezzatino',
      'E2E T25 Vellutata di ceci',
      'E2E T25 Torta rustica',
      'e2e-t25',
      'E2E T25 mix della casa',
      // FIX-15 (D14 a): a dessert as strong as the others, never a draft.
      'E2E T25 Tiramisù della domenica',
    ],
  },
  // T32: the products added with a barcode (the OFF fixture "Penne rigate" → catalog penne,
  // an unknown code named by hand, a code read while OFF does not answer).
  'barcode.spec.ts': {
    weeks: ['2028-02-07'],
    names: ['penne', 'E2E T32 Biscotti della nonna', 'E2E T32 Grissini'],
  },
  // T43: runs on the second app server (fake Bring! account, its own database): the week
  // of the list sent to Bring!, the recipe and the manual item.
  'bring.spec.ts': { weeks: ['2028-03-06'], names: ['E2E T43 Frittata di zucchine', 'E2E T43 detersivo'] },
  // T51: the home of Wednesday 2028-06-07 (meals, a card, questions, an expiry, a stock) and
  // the first launch, on a day before any data of the shared database (2026-06-01 week).
  'home.spec.ts': {
    weeks: ['2026-06-01', '2028-06-05'],
    names: [
      'E2E T51 Porridge del mercoledì',
      'E2E T51 Vellutata di zucca',
      'E2E T51 Frittata del martedì',
      'oats',
      'semolina',
      'honey',
      'chives',
      'stracchino',
      'pumpkin',
      'cinnamon',
    ],
  },
  // T53: runs on the third app server (empty recipe book, its own database): the demo data
  // of backend/app/seed/demo.yaml land in the week of the browser's day and the one before.
  // Its recipes, guests and products live only in that database, so they are not names here
  // (some, like "Lasagne alla bolognese", are also names of other specs on the shared one).
  'demo.spec.ts': { weeks: ['2028-07-03', '2028-07-10'], names: [] },
  // T60: the typical week of §5.3 (step 12), without and with Bring!, on the server with the
  // fake Bring! account: the Sunday's week and the planned one of each variant, its recipes
  // and its products (`typical-week.ts`; the two variants never share a product).
  'typical-week.spec.ts': {
    weeks: VARIANTS.flatMap(variantWeeks),
    names: VARIANTS.flatMap(variantNames),
  },
};

const ISO_DAY = /^(\d{4})-(\d{2})-(\d{2})$/;
const DAY_MS = 86_400_000;

/** Parse `YYYY-MM-DD` as a calendar day (UTC midnight), or `null` if it is not a real day. */
function parseDay(day: string): Date | null {
  const match = ISO_DAY.exec(day);
  if (match === null) return null;
  const [, y, m, d] = match.map(Number) as [number, number, number, number];
  const date = new Date(Date.UTC(y, m - 1, d));
  if (date.getUTCFullYear() !== y || date.getUTCMonth() !== m - 1 || date.getUTCDate() !== d) {
    return null;
  }
  return date;
}

/** True if `day` is a valid `YYYY-MM-DD` Monday (the first day of a week, PIANO.md §2). */
export function isMonday(day: string): boolean {
  return parseDay(day)?.getUTCDay() === 1;
}

/** `day` (`YYYY-MM-DD`) moved by `days` calendar days. */
export function addDays(day: string, days: number): string {
  const date = parseDay(day);
  if (date === null) throw new Error(`not a YYYY-MM-DD day: "${day}"`);
  return new Date(date.getTime() + days * DAY_MS).toISOString().slice(0, 10);
}

/**
 * Problems of `registry` given the spec files that exist (paths relative to `e2e/`).
 * An empty list means the registry is consistent.
 */
export function registryProblems(
  registry: Readonly<Record<string, SpecData>>,
  specFiles: readonly string[],
): string[] {
  const problems: string[] = [];
  const existing = new Set(specFiles);
  for (const file of specFiles) {
    if (!(file in registry)) {
      problems.push(`${file}: spec missing from e2e/support/data-registry.ts`);
    }
  }
  const weekOwner = new Map<string, string>();
  const nameOwner = new Map<string, string>();
  for (const [file, data] of Object.entries(registry)) {
    if (!existing.has(file)) problems.push(`${file}: registered but the spec does not exist`);
    for (const week of data.weeks) {
      if (!isMonday(week)) problems.push(`${file}: week "${week}" is not a YYYY-MM-DD Monday`);
      const owner = weekOwner.get(week);
      if (owner !== undefined) problems.push(`week ${week} used by both ${owner} and ${file}`);
      else weekOwner.set(week, file);
    }
    for (const name of data.names) {
      const key = name.trim().toLocaleLowerCase('it');
      if (key === '') problems.push(`${file}: empty name`);
      const owner = nameOwner.get(key);
      if (owner !== undefined) problems.push(`name "${name}" used by both ${owner} and ${file}`);
      else nameOwner.set(key, file);
    }
  }
  return problems;
}

/** The registry entry of a spec file (path relative to `e2e/`); throws if it is missing. */
export function dataFor(
  specFile: string,
  registry: Readonly<Record<string, SpecData>> = DATA_REGISTRY,
): SpecData {
  const data = registry[specFile];
  if (data === undefined) {
    throw new Error(`${specFile}: add the spec to e2e/support/data-registry.ts`);
  }
  return data;
}
