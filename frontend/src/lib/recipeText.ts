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

// --- durations for the timers of the cooking mode (T52) ---------------------------------

const SECONDS: Record<string, number> = {
  ore: 3600, ora: 3600, h: 3600, hours: 3600, hour: 3600, hrs: 3600, hr: 3600,
  minuti: 60, minuto: 60, min: 60, minutes: 60, minute: 60, mins: 60,
  secondi: 1, secondo: 1, sec: 1, seconds: 1, second: 1, secs: 1,
};

const WORD_SECONDS: readonly [RegExp, number | null][] = [
  [new RegExp(`^un${APOSTROPHE}ora\\s+e\\s+mezz[ao]$`, 'iu'), 5400],
  [new RegExp(`^un${APOSTROPHE}ora$`, 'iu'), 3600],
  [new RegExp(`^(?:mezz${APOSTROPHE}ora|mezzora)$`, 'iu'), 1800],
  [/^un\s+minuto$/iu, 60],
  [/^un\s+paio\s+di\s+ore$/iu, 7200],
  [/^un\s+paio\s+di\s+minuti$/iu, 120],
  [/^half\s+an\s+hour$/iu, 1800],
  [/^an\s+hour\s+and\s+a\s+half$/iu, 5400],
  [/^an\s+hour$/iu, 3600],
  [/^a\s+minute$/iu, 60],
  [/^a\s+couple\s+of\s+hours$/iu, 7200],
  [/^a\s+couple\s+of\s+minutes$/iu, 120],
  // "qualche minuto", "pochi minuti": no number, no timer.
];

const NUMERIC_DURATION = new RegExp(
  String.raw`^(?<value>${NUMBER})(?:\s*(?:-|–|—|o|a|or|to)\s*${NUMBER})?\s*(?<unit>${UNITS})(?<half>\s+e\s+mezz[ao])?$`,
  'iu',
);

/**
 * The seconds of a duration found by `highlightSegments` ("10 minuti", "1 ora e mezza",
 * "mezz'ora", "25 minutes"), or `null` when it has no number ("qualche minuto"). A range
 * ("10-12 minuti") gives its **lower** bound: the timer rings when it is time to check.
 */
export function durationSeconds(text: string): number | null {
  const trimmed = text.trim();
  for (const [pattern, seconds] of WORD_SECONDS) if (pattern.test(trimmed)) return seconds;
  const match = NUMERIC_DURATION.exec(trimmed);
  if (!match?.groups) return null;
  const unit = SECONDS[match.groups.unit!.toLowerCase()];
  const value = Number(match.groups.value!.replace(',', '.'));
  if (unit === undefined || !Number.isFinite(value) || value <= 0) return null;
  return Math.round((value + (match.groups.half ? 0.5 : 0)) * unit);
}

export interface StepTimer {
  /** The duration as written in the step ("10 minuti"). */
  text: string;
  seconds: number;
}

/** The timers a step offers: its durations with a number, in order, without repeats. */
export function stepTimers(text: string): StepTimer[] {
  const found: StepTimer[] = [];
  for (const segment of highlightSegments(text)) {
    if (segment.kind !== 'duration') continue;
    const seconds = durationSeconds(segment.text);
    if (seconds !== null && !found.some((timer) => timer.seconds === seconds)) {
      found.push({ text: segment.text, seconds });
    }
  }
  return found;
}

// --- ingredients named in a step (T52) ---------------------------------------------------

function words(text: string): string[] {
  return text
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .toLowerCase()
    .split(/[^\p{L}]+/u)
    .filter(Boolean);
}

/** "zucchine" → "zucchin", "uova" → "uov": the start shared by singular and plural. */
function stem(word: string): string {
  let result = word;
  if (result.length >= 4 && result.endsWith('s')) result = result.slice(0, -1);
  if (result.length >= 4) result = result.replace(/[aeiou]$/u, '');
  return result;
}

/**
 * True if the text of a step names one of `names` (catalog names, the line's label):
 * a word of 4 letters or more of a name (or its stem) starts a word of the step. Accents
 * and case do not count. Display only: a missed or extra match changes nothing else.
 */
export function stepMentions(stepText: string, names: readonly string[]): boolean {
  const stepWords = words(stepText);
  return names.some((name) =>
    words(name)
      .filter((word) => word.length >= 4)
      .some((word) => {
        const start = stem(word);
        return stepWords.some((stepWord) => stepWord.startsWith(start));
      }),
  );
}
