import { describe, expect, it } from 'vitest';

import { addTag, EMPTY_FORM, toRecipeInput, validateForm } from './form';

describe('validateForm', () => {
  it('requires a title and a category', () => {
    expect(validateForm({ ...EMPTY_FORM, title: '   ' })).toEqual({
      title: 'titleRequired',
      category: 'categoryRequired',
    });
  });

  it('accepts empty times and refuses words or more than a day', () => {
    const base = { ...EMPTY_FORM, title: 'Torta', category: 'dessert' };
    expect(validateForm(base)).toEqual({});
    expect(validateForm({ ...base, prep_min: 'dieci', cook_min: '1441' })).toEqual({
      prep_min: 'minutesInvalid',
      cook_min: 'minutesInvalid',
    });
  });
});

describe('tags', () => {
  it('are cleaned like the server does and never doubled', () => {
    expect(addTag(['pesce'], '  Al   Forno ')).toEqual(['pesce', 'al forno']);
    expect(addTag(['pesce'], 'Pesce')).toEqual(['pesce']);
    expect(addTag(['pesce'], '  ')).toEqual(['pesce']);
  });
});

describe('toRecipeInput', () => {
  it('sends the pasted texts, the minutes as numbers and the tag still being typed', () => {
    const input = toRecipeInput(
      {
        ...EMPTY_FORM,
        title: ' Torta salata ',
        category: 'main_course',
        tags: ['forno'],
        prep_min: '15',
        cook_min: '',
        ingredients_text: '## Base\n300 g di farina',
        steps_text: 'Impastate.',
      },
      'Estate',
    );
    expect(input).toEqual({
      title: 'Torta salata',
      category: 'main_course',
      tags: ['forno', 'estate'],
      servings: 2,
      prep_min: 15,
      cook_min: null,
      difficulty: null,
      notes: '',
      ingredients_text: '## Base\n300 g di farina',
      steps_text: 'Impastate.',
      source_url: null,
    });
  });
});
