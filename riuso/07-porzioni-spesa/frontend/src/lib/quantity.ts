/**
 * Formatting of the quantities computed by the server (T16, PIANO §4.13).
 *
 * The server scales and rounds (`app/domain/scaling.py`, one function for the recipe
 * page, cooking mode, plan and shopping list) and returns numbers and unit codes: here
 * we only turn them into text in the language of the UI ("1,25 kg", "2½ cucchiai",
 * "2 (1,5)"). No rounding and no scaling happen in the client.
 */
import type { TFunction } from 'i18next';

/** `display` of a scaled line (docs/API.md, "Ricette": `RecipeLine.scaled.display`). */
export interface DisplayQuantity {
  amount: number;
  unit: string;
  whole: number;
  fraction: string | null;
  exact: number | null;
}

/** Units the client knows how to name (`common:units.*`). */
export const UNITS = [
  'g', 'kg', 'ml', 'l', 'tbsp', 'tsp', 'pinch', 'clove', 'bunch', 'stalk', 'head', 'pack', 'piece',
] as const;

const GLYPHS: Record<string, string> = { '1/4': '¼', '1/2': '½', '3/4': '¾' };

/** A number in the UI language: "1,25" in Italian, "1.25" in English (at most 2 decimals). */
export function formatNumber(value: number, language: string): string {
  return new Intl.NumberFormat(language, { maximumFractionDigits: 2 }).format(value);
}

/** The number of a display quantity: "2½", "¾", "1,25", "340". */
export function formatAmount(display: DisplayQuantity, language: string): string {
  const glyph = display.fraction ? GLYPHS[display.fraction] : undefined;
  if (glyph) return `${display.whole > 0 ? formatNumber(display.whole, language) : ''}${glyph}`;
  return formatNumber(display.amount, language);
}

/**
 * Number and unit: "340 g", "1,25 kg", "2½ cucchiai", "2 (1,5)".
 *
 * `withUnit: false` gives the number alone: for pieces (the name of the ingredient
 * says what is counted: "2 uova") and when the text of the line already names the
 * unit (`split.keeps_unit`: "2 foglie di alloro").
 */
export function formatQuantity(
  t: TFunction,
  display: DisplayQuantity,
  language: string,
  { withUnit = true }: { withUnit?: boolean } = {},
): string {
  let amount = formatAmount(display, language);
  if (display.exact !== null) {
    amount = t('common:quantity.exact', { amount, exact: formatNumber(display.exact, language) });
  }
  const known = (UNITS as readonly string[]).includes(display.unit);
  if (!withUnit || display.unit === 'piece' || !known) return amount;
  // ½ cucchiaio, 1 cucchiaio, 2 cucchiai: singular up to 1.
  const count = display.amount <= 1 ? 1 : 2;
  return t('common:quantity.amount', { amount, unit: t(`common:units.${display.unit}`, { count }) });
}
