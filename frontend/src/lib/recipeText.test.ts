import { describe, expect, it } from 'vitest';

import { highlightSegments } from './recipeText';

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
