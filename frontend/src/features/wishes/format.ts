/**
 * Pure helpers of the wishes row (no React): limits, names, summary, words.
 * The limits mirror `app/domain/wishes.py` and `app/domain/recipes.py` (the server checks).
 */
import { parseDay } from '../../lib/today';
import type { PantryIngredient, WeekWishes, WishIngredient } from './types';

export const MAX_WORDS = 10;
export const MAX_WORD_LENGTH = 40;
export const MAX_INGREDIENTS = 20;
export const MAX_INGREDIENT_TEXT = 80;
/**
 * Tags of the recipe book offered as chips (the most used first), plus the selected ones;
 * the others are behind "Altri (N)". Few, so the row of chips (one line that scrolls
 * sideways on the phone) stays short to swipe (FIX-23, docs/DECISIONI.md).
 */
export const MAX_TAG_CHIPS = 6;

/** Lowercase, without accents, single spaces: the server's `normalize` for a text key. */
export function itemKey(text: string): string {
  return text
    .normalize('NFKD')
    .replace(/\p{M}/gu, '')
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .join(' ');
}

/** The name in the UI language, with a capital first letter. */
export function shownName(item: { name_it: string; name_en: string }, language: string): string {
  const name = language.startsWith('en') ? item.name_en : item.name_it;
  return name.charAt(0).toLocaleUpperCase(language) + name.slice(1);
}

/** "15 set" in `language`. */
export function shortDate(day: string, language: string): string {
  return new Intl.DateTimeFormat(language, { day: 'numeric', month: 'short' }).format(parseDay(day));
}

/** Words as the server stores them: split on commas, cleaned, no duplicates (case and accents ignored). */
export function splitWords(entries: readonly string[]): string[] {
  const seen = new Set<string>();
  const words: string[] = [];
  for (const entry of entries) {
    for (const part of entry.split(',')) {
      const word = part.trim().replace(/\s+/g, ' ');
      const key = itemKey(word);
      if (word && !seen.has(key)) {
        seen.add(key);
        words.push(word);
      }
    }
  }
  return words;
}

/** The first `limit` tags of the recipe book, plus the selected ones that are not among them. */
export function visibleTags(inUse: readonly string[], selected: readonly string[], limit: number): string[] {
  const shown = inUse.slice(0, limit);
  return [...shown, ...selected.filter((tag) => !shown.includes(tag))];
}

/**
 * The tag chips of the row and how many are reachable only through "Altri (N)" (FIX-21).
 *
 * Closed: `visibleTags` (the most used first, then the selected ones). Open: every tag of
 * the recipe book, most used first, then the selected ones no recipe uses any more; the
 * order does not depend on what is selected, so a chip never moves under the finger.
 * `others` is the same open or closed: with 0 there is no "Altri" chip.
 */
export function tagChips(
  inUse: readonly string[],
  selected: readonly string[],
  limit: number,
  expanded: boolean,
): { tags: string[]; others: number } {
  const closed = visibleTags(inUse, selected, limit);
  const others = inUse.filter((tag) => !closed.includes(tag)).length;
  const tags = expanded ? [...inUse, ...selected.filter((tag) => !inUse.includes(tag))] : closed;
  return { tags, others };
}

/** One line for the closed row: tags, words, ingredients chosen and from the pantry. */
export function summary(wishes: WeekWishes, language: string): string {
  const names = (items: readonly (WishIngredient | PantryIngredient)[]) =>
    items.map((item) => shownName(item, language));
  return [...wishes.tags, ...wishes.words, ...names(wishes.ingredients), ...names(wishes.from_pantry)].join(' · ');
}
