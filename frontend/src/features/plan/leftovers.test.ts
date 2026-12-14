import { describe, expect, it } from 'vitest';

import { leftoverOrigins, leftoverTargets } from './leftovers';
import type { Meal, Slot } from './types';

let nextId = 1;
function slot(date: string, meal: Meal, extra: Partial<Slot> = {}): Slot {
  return {
    id: nextId++,
    date,
    meal,
    kind: 'empty',
    recipe: null,
    people: 1,
    guest_names: [],
    servings: 1,
    skipped: false,
    cooked_at: null,
    done: false,
    can_skip: false,
    leftovers: null,
    leftover_of: null,
    leftover_issue: null,
    draft_recipe_id: null,
    draft_reasons: [],
    draft: null,
    ...extra,
  };
}

const RECIPE = { id: 7, title: 'Lasagne', category: 'first_course', photo_url: null, total_min: 60, deleted: false };

describe('leftover candidates (display only, the server decides)', () => {
  const origin = slot('2026-12-15', 'dinner', {
    kind: 'recipe',
    recipe: RECIPE,
    people: 2,
    servings: 4,
    leftovers: { spare_servings: 2, until: '2026-12-17', target: null, slot_ids: [] },
  });
  const sameLunch = slot('2026-12-15', 'lunch');
  const nextLunch = slot('2026-12-16', 'lunch');
  const tooMany = slot('2026-12-16', 'dinner', { people: 3 });
  const full = slot('2026-12-17', 'lunch', { kind: 'free' });
  const lastDinner = slot('2026-12-17', 'dinner', { people: 2 });
  const tooLate = slot('2026-12-18', 'lunch');
  const week = [sameLunch, origin, nextLunch, tooMany, full, lastDinner, tooLate];

  it('targets: empty, after the origin, not before today, until the last day, enough servings', () => {
    expect(leftoverTargets(origin, week, '2026-12-15')).toEqual([nextLunch, lastDinner]);
    expect(leftoverTargets(origin, week, '2026-12-17')).toEqual([lastDinner]);
  });

  it('no targets from a skipped meal or a meal without spare servings', () => {
    expect(leftoverTargets({ ...origin, skipped: true }, week, '2026-12-15')).toEqual([]);
    expect(leftoverTargets({ ...origin, leftovers: null }, week, '2026-12-15')).toEqual([]);
  });

  it('origins of an empty slot are the meals whose leftovers fit it', () => {
    expect(leftoverOrigins(nextLunch, week, '2026-12-15')).toEqual([origin]);
    expect(leftoverOrigins(tooMany, week, '2026-12-15')).toEqual([]);
    expect(leftoverOrigins(sameLunch, week, '2026-12-15')).toEqual([]);
  });
});
