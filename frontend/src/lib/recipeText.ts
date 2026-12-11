/**
 * Display-only derivations from the text of the steps (PIANO.md §2, "Architettura":
 * the single module `src/lib/recipeText.ts`, copied from riuso/07 by T11).
 *
 * Today: durations and temperatures inside the text of a step, highlighted on the
 * recipe page (PIANO.md §4.1: "10 minuti", "180°"). Pure function, Italian and English.
 * The cooking mode (T52) needs the same detection for its timers: extend this module
 * (e.g. return the minutes of a duration) instead of writing a second one.
 */

export type SegmentKind = 'text' | 'duration' | 'temperature';

export interface Segment {
  kind: SegmentKind;
  text: string;
}

const APOSTROPHE = "['’]";
const NUMBER = String.raw`\d+(?:[.,]\d+)?`;
const RANGE = String.raw`${NUMBER}(?:\s*(?:-|–|—|o|a|or|to)\s*${NUMBER})?`;
const UNITS = [
  'ore', 'ora', 'h', 'minuti', 'minuto', 'min', 'secondi', 'secondo', 'sec',
  'hours', 'hour', 'hrs', 'hr', 'minutes', 'minute', 'mins', 'seconds', 'second', 'secs',
].join('|');
const WORD_DURATIONS = [
  `un${APOSTROPHE}ora(?:\\s+e\\s+mezz[ao])?`,
  `mezz${APOSTROPHE}ora`,
  'mezzora',
  'un\\s+minuto',
  'un\\s+paio\\s+di\\s+(?:ore|minuti)',
  'qualche\\s+minuto',
  'pochi\\s+minuti',
  'half\\s+an\\s+hour',
  'an\\s+hour(?:\\s+and\\s+a\\s+half)?',
  'a\\s+minute',
  'a\\s+couple\\s+of\\s+(?:hours|minutes)',
].join('|');

const DURATION = String.raw`(?:${RANGE})\s*(?:${UNITS})(?:\s+e\s+mezz[ao])?(?![\p{L}\d])|(?:${WORD_DURATIONS})(?![\p{L}])`;
const TEMPERATURE = String.raw`${RANGE}\s*(?:°\s*[CF]?|º\s*[CF]?|gradi|degrees)(?![\p{L}])`;

const PATTERN = new RegExp(
  String.raw`(?<![\p{L}\d])(?:(?<temperature>${TEMPERATURE})|(?<duration>${DURATION}))`,
  'giu',
);

/** Split `text` into plain, duration and temperature segments (concatenated they give `text`). */
export function highlightSegments(text: string): Segment[] {
  const segments: Segment[] = [];
  let index = 0;
  for (const match of text.matchAll(PATTERN)) {
    const start = match.index ?? 0;
    if (start > index) segments.push({ kind: 'text', text: text.slice(index, start) });
    segments.push({ kind: match.groups?.temperature ? 'temperature' : 'duration', text: match[0] });
    index = start + match[0].length;
  }
  if (index < text.length) segments.push({ kind: 'text', text: text.slice(index) });
  return segments;
}
