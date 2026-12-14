/** Cooking mode (docs/API.md, "Modalità cottura (T52)"). */
import type { MealCard } from '../cards/types';

/** The meal of today's plan a "Cucina ora" belongs to (`GET /api/cooking/plan-meal`). */
export interface PlanMealSlot {
  id: number;
  date: string;
  meal: 'lunch' | 'dinner';
  servings: number;
}

/** `POST /api/cooking/finish`. */
export interface FinishInput {
  recipe_id: number;
  servings: number;
  slot_id: number | null;
}

/** The final card: the card of the meal of the plan, or of the cooking outside the plan. */
export type CookingCard = MealCard;
