/**
 * Formatting of the quantities computed by the server (T08, PIANO.md §4.3, §4.6).
 *
 * The server scales and rounds (`app/domain/scaling.py`, `app/domain/shopping.py`) and
 * returns numbers and unit codes: here we only turn them into text in the language of
 * the UI ("1,25 kg", "2½ cucchiai", "2 (1,5)", "circa 20 g", "1 confezione da 6").
 * No rounding and no scaling happen in the client. Translations: namespace `quantity`.
 */
import type { TFunction } from 'i18next';

/** A rounded quantity: `DisplayQuantity` of `app/domain/scaling.py` (docs/API.md). */
export interface DisplayQuantity {
  amount: number;
  unit: string;
  whole: number;
  fraction: string | null;
  exact: number | null;
}

/** How a quantity of the shopping list is worded (`QuantityKind` of `app/domain/shopping.py`). */
export type QuantityKind = 'about' | 'amount' | 'count' | 'packages';

/** An indicative quantity (`IndicativeQuantity` of `app/domain/shopping.py`, docs/API.md). */
export interface IndicativeQuantity {
  kind: QuantityKind;
  display: DisplayQuantity;
  package_size: number | null;
}

/** Units the client knows how to name (`quantity:units.*`). */
export const UNITS = [
  'g', 'kg', 'ml', 'l', 'tbsp', 'tsp', 'cup', 'pinch', 'clove', 'bunch', 'stalk', 'head', 'pack',
  'can', 'jar', 'piece',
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
    amount = t('quantity:exact', { amount, exact: formatNumber(display.exact, language) });
  }
  const known = (UNITS as readonly string[]).includes(display.unit);
  if (!withUnit || display.unit === 'piece' || !known) return amount;
  // ½ cucchiaio, 1 cucchiaio, 2 cucchiai: singular up to 1.
  const count = display.amount <= 1 ? 1 : 2;
  return t('quantity:amount', { amount, unit: t(`quantity:units.${display.unit}`, { count }) });
}

/**
 * An indicative quantity of the shopping list: "circa 20 g", "1 mazzetto", "4",
 * "1 kg", "1 confezione da 6". Pieces are a number alone: the list shows them next
 * to the name of the item ("Zucchine · 4").
 */
export function formatIndicative(
  t: TFunction,
  quantity: IndicativeQuantity,
  language: string,
): string {
  switch (quantity.kind) {
    case 'about':
      return t('quantity:about', { quantity: formatQuantity(t, quantity.display, language) });
    case 'packages':
      if (quantity.package_size === null) break;
      return t('quantity:packages', {
        count: quantity.display.whole,
        size: formatNumber(quantity.package_size, language),
      });
    case 'amount':
    case 'count':
      break;
  }
  return formatQuantity(t, quantity.display, language);
}
