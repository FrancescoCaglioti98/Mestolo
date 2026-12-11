/**
 * Display-only derivations from the text of the steps (PIANO §2, "Architettura": the
 * single module `src/lib/recipeText.ts`, created by T13 and reused by T60).
 *
 * Today: durations and temperatures inside the text of a step, highlighted on the
 * recipe page (PIANO §4.2: "2 ore", "180°"). Pure function, Italian and English.
 * T60 (cooking mode) needs the same detection for its timers: extend this module
 * (e.g. return the minutes of a duration, match ingredients to steps) instead of
 * writing a second one (Lezioni §5, "Duplicati di helper").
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

/**
 * Does the text mention an oven temperature ("180°", "200 °C", "180 gradi")? Used by
 * the warning on baking tin and times when the servings change a lot (PIANO §4.13, T16).
 */
export function hasTemperature(text: string): boolean {
  return highlightSegments(text).some((segment) => segment.kind === 'temperature');
}
