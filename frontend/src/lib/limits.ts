/**
 * Limits shared with the backend. `MAX_SERVINGS` is the largest number of people at a
 * table or servings to cook (household size, people and servings of a meal,
 * `?servings=N`): the same value as `backend/app/domain/limits.py`, checked by
 * `backend/tests/test_limits.py`.
 */
export const MAX_SERVINGS = 99;
