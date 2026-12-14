import { describe, expect, it } from 'vitest';

import { durationSeconds, highlightSegments, stepMentions, stepTimers } from './recipeText';

function marked(text: string): string[] {
  return highlightSegments(text)
    .filter((segment) => segment.kind !== 'text')
    .map((segment) => `${segment.kind}:${segment.text}`);
}

describe('highlightSegments', () => {
  it('keeps the whole text', () => {
    const text = 'Cuocete per 10 minuti a 180°C, poi lasciate riposare 2-3 ore.';
    expect(highlightSegments(text).map((s) => s.text).join('')).toBe(text);
  });

  it.each([
    ['Cuocete per 10 minuti.', ['duration:10 minuti']],
    ['Lasciate lievitare 2 ore', ['duration:2 ore']],
    ['Riposo 2-3 ore in frigo', ['duration:2-3 ore']],
    ['Bollite per 1 ora e mezza', ['duration:1 ora e mezza']],
    ["Cuocete per un'ora", ["duration:un'ora"]],
    ['Cuocete per un’ora e mezza', ['duration:un’ora e mezza']],
    ["Lasciate riposare mezz'ora", ["duration:mezz'ora"]],
    ['Mescolate per 30 sec.', ['duration:30 sec']],
    ['Bake for 25 minutes at 200 °C', ['duration:25 minutes', 'temperature:200 °C']],
    ['Simmer for an hour', ['duration:an hour']],
    ['Forno a 180°', ['temperature:180°']],
    ['Forno statico a 180 gradi per 40 min', ['temperature:180 gradi', 'duration:40 min']],
    ['Scaldate il forno a 160-170 °C', ['temperature:160-170 °C']],
  ])('%s', (text, expected) => {
    expect(marked(text)).toEqual(expected);
  });

  it.each([
    'Aggiungete 2 spicchi d’aglio',
    'Unite 200 g di farina',
    'Tagliate 3 ortaggi',
    'Usate 2 minestre',
    'Ora aggiungete il sale',
  ])('does not mark quantities or words: %s', (text) => {
    expect(marked(text)).toEqual([]);
  });
});

describe('durationSeconds (timers of the cooking mode)', () => {
  it.each([
    ['10 minuti', 600],
    ['1 minuto', 60],
    ['2 ore', 7200],
    ['1 ora e mezza', 5400],
    ['1,5 ore', 5400],
    ['30 sec', 30],
    ['10-12 minuti', 600],
    ['25 minutes', 1500],
    ["un'ora", 3600],
    ['un’ora e mezza', 5400],
    ["mezz'ora", 1800],
    ['un paio di minuti', 120],
    ['an hour and a half', 5400],
    ['half an hour', 1800],
  ])('%s → %i s', (text, seconds) => {
    expect(durationSeconds(text)).toBe(seconds);
  });

  it.each(['qualche minuto', 'pochi minuti', '180°C', 'zucchine'])('%s → no timer', (text) => {
    expect(durationSeconds(text)).toBeNull();
  });
});

describe('stepTimers', () => {
  it('offers a timer for every duration with a number, once', () => {
    expect(stepTimers('Cuocete 10 minuti a 180°C, girate e ancora 10 minuti; poi riposo 2 ore.')).toEqual([
      { text: '10 minuti', seconds: 600 },
      { text: '2 ore', seconds: 7200 },
    ]);
    expect(stepTimers('Mescolate per qualche minuto.')).toEqual([]);
  });
});

describe('stepMentions', () => {
  it('finds a name in the step, singular or plural, without accents', () => {
    expect(stepMentions('Tagliate le zucchine a rondelle.', ['zucchina'])).toBe(true);
    expect(stepMentions('Sbattete le uova.', ['uovo', 'egg'])).toBe(true);
    expect(stepMentions('Unite i funghi porcini.', ['funghi porcini'])).toBe(true);
    expect(stepMentions('Aggiungete il caffè.', ['caffe'])).toBe(true);
  });

  it('ignores short words and names not in the step', () => {
    expect(stepMentions('Tagliate le zucchine.', ['farina 00'])).toBe(false);
    expect(stepMentions('Mettete il sale.', ['di'])).toBe(false);
  });
});
