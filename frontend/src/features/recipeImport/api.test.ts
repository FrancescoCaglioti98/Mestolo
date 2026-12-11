import { describe, expect, it } from 'vitest';

import { ApiError } from '../../lib/api';
import { formOfDraft, importProblem, sourceHost } from './api';
import type { ImportDraft } from './types';

const DRAFT: ImportDraft = {
  source_url: 'https://www.cookist.it/pasta-alla-norma/',
  title: 'Pasta alla Norma',
  language: 'it',
  servings: 4,
  prep_min: null,
  cook_min: 45,
  tags: ['melanzane'],
  image_token: null,
  image_preview_url: null,
  ingredients_text: '## Per il sugo\n400 g di pomodori pelati',
  steps_text: 'Cuocete.',
  duplicates: [],
};

describe('importProblem', () => {
  it('reads the codes of the server', () => {
    const invalid = new ApiError(400, { detail: { code: 'invalid_url', params: { problem: 'scheme' } } });
    expect(importProblem(invalid)).toEqual({ kind: 'invalid_url', problem: 'scheme' });
    const http = new ApiError(502, { detail: { code: 'import_failed', params: { reason: 'http_status', status: 403 } } });
    expect(importProblem(http)).toEqual({ kind: 'import_failed', reason: 'http_status', status: 403 });
    const noRecipe = new ApiError(422, { detail: { code: 'import_failed', params: { reason: 'no_recipe' } } });
    expect(importProblem(noRecipe)).toEqual({ kind: 'import_failed', reason: 'no_recipe', status: null });
  });

  it('turns anything else into a failed import (the empty editor, never a dead end)', () => {
    const unknownReason = new ApiError(502, { detail: { code: 'import_failed', params: { reason: 'new' } } });
    expect(importProblem(unknownReason)).toEqual({ kind: 'import_failed', reason: 'unknown', status: null });
    expect(importProblem(new ApiError(500, 'Internal Server Error'))).toEqual({
      kind: 'import_failed',
      reason: 'unknown',
      status: null,
    });
    expect(importProblem(new TypeError('Failed to fetch'))).toEqual({
      kind: 'import_failed',
      reason: 'unknown',
      status: null,
    });
  });
});

describe('formOfDraft', () => {
  it('fills the editor with the draft and leaves the category to the user', () => {
    expect(formOfDraft(DRAFT)).toEqual({
      title: 'Pasta alla Norma',
      category: null,
      tags: ['melanzane'],
      servings: 4,
      prep_min: '',
      cook_min: '45',
      difficulty: null,
      notes: '',
      ingredients_text: '## Per il sugo\n400 g di pomodori pelati',
      steps_text: 'Cuocete.',
      source_url: 'https://www.cookist.it/pasta-alla-norma/',
      language: 'it',
    });
  });
});

describe('sourceHost', () => {
  it('shows the site without www', () => {
    expect(sourceHost('https://www.budgetbytes.com/one-pot-chili-mac/')).toBe('budgetbytes.com');
    expect(sourceHost('not a url')).toBe('not a url');
  });
});
