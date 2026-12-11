/**
 * Which slots of the shown week can be linked by leftovers (PIANO.md §4.5, Lezioni §6.4),
 * for the two "choose" paths of the UI: a long press on "Metti negli avanzi" (choose the
 * target) and "Avanzi di…" in the sheet of an empty slot (choose the origin).
 *
 * Display only: the server decides (`POST /api/plan/slots/{id}/leftovers` checks the same
 * rules and answers with a code). The fields come from the server (`leftovers.until`,
 * `leftovers.spare_servings`), nothing is recomputed here.
 */
import { mealOrder } from './dates';
import type { Slot } from './types';

function after(a: Slot, b: Slot): boolean {
  return mealOrder(a.date, a.meal) > mealOrder(b.date, b.meal);
}

/** True if the leftovers of `origin` can go to `target` (empty, later, in time, enough). */
export function canTakeLeftovers(origin: Slot, target: Slot, today: string): boolean {
  const leftovers = origin.leftovers;
  if (origin.kind !== 'recipe' || origin.skipped || leftovers === null) return false;
  return (
    target.kind === 'empty' &&
    after(target, origin) &&
    target.date >= today &&
    target.date <= leftovers.until &&
    target.people <= leftovers.spare_servings
  );
}

/** The empty slots of `slots` where the leftovers of `origin` can go, in order. */
export function leftoverTargets(origin: Slot, slots: readonly Slot[], today: string): Slot[] {
  return slots.filter((slot) => canTakeLeftovers(origin, slot, today));
}

/** The meals of `slots` whose leftovers can fill the empty slot `target`, in order. */
export function leftoverOrigins(target: Slot, slots: readonly Slot[], today: string): Slot[] {
  return slots.filter((slot) => canTakeLeftovers(slot, target, today));
}
