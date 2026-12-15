/**
 * Display helpers of the recipe book (pure, no React): times, names, sections and
 * scaled lines. Quantities are computed by the server and only formatted here
 * (`src/lib/quantity.ts`).
 */
import type { TFunction } from 'i18next';

import { formatQuantity } from '../../lib/quantity';
import { parseDay } from '../../lib/today';
import type { IngredientRef, ParsedLine, RecipeLine } from './types';

/** "25 min", "1 h", "1 h 30 min". */
export function formatMinutes(t: TFunction, minutes: number): string {
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  if (hours === 0) return t('recipes:time.minutes', { minutes: rest });
  if (rest === 0) return t('recipes:time.hours', { hours });
  return t('recipes:time.hoursMinutes', { hours, minutes: rest });
}

/** The name of a catalog entry in the UI language. */
export function ingredientName(ingredient: IngredientRef, language: string): string {
  return language.startsWith('en') ? ingredient.name_en : ingredient.name_it;
}

/** A `YYYY-MM-DD` day in words: "9 dicembre 2026". */
export function formatDay(day: string, language: string): string {
  return new Intl.DateTimeFormat(language, { day: 'numeric', month: 'long', year: 'numeric' }).format(
    parseDay(day),
  );
}

export interface Section<T> {
  /** Name of the section (`""` = lines before any heading). */
  group: string;
  items: T[];
}

/** Consecutive items with the same `group`, in order (sections of ingredients or steps). */
export function groupBySection<T extends { group: string }>(items: readonly T[]): Section<T>[] {
  const sections: Section<T>[] = [];
  for (const item of items) {
    const last = sections.at(-1);
    if (last && last.group === item.group) last.items.push(item);
    else sections.push({ group: item.group, items: [item] });
  }
  return sections;
}

export interface ShownLine {
  /** The quantity to put in evidence (`null` = show `text` alone). */
  amount: string | null;
  /** The rest of the line. */
  text: string;
  /** Where the amount goes ("300 g di farina" → first, "Spaghetti 320 g" → last). */
  amountFirst: boolean;
}

/**
 * A recipe line at the shown servings: the scaled quantity + the text without its
 * amount when the server scaled it, otherwise the line as written (docs/API.md,
 * "Oggetto Recipe": `display`, `scaled`, `split`).
 */
export function shownLine(t: TFunction, line: RecipeLine, language: string): ShownLine {
  if (line.scaled && line.display && line.split) {
    return {
      amount: formatQuantity(t, line.display, language, { withUnit: !line.split.keeps_unit }),
      text: line.split.label,
      amountFirst: line.split.amount_first,
    };
  }
  return { amount: null, text: line.raw_text, amountFirst: true };
}

/**
 * The quantity of a line of the editor preview: "450 g", "½ cucchiaino", "3"; the
 * note ("q.b.") when there is none. The server sends it already rounded with the
 * steps of the recipe page (`display`, FIX-26): "1 lb" is shown "450 g", never
 * "453,6 g". The exact `quantity` is what is saved, not what is shown.
 */
export function previewQuantity(t: TFunction, line: ParsedLine, language: string): string {
  return line.display ? formatQuantity(t, line.display, language) : line.note;
}
