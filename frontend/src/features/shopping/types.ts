/** Types of the shopping list API (docs/API.md, "Lista della spesa (T41)"). */
import type { DisplayQuantity, IndicativeQuantity } from '../../lib/quantity';

export type Section = 'check' | 'buy' | 'cart';
/** Units a bought quantity can be typed in: pieces, weight, packs (§4.6). */
export type PurchaseUnit = 'g' | 'ml' | 'piece' | 'pack';

export interface Prefill {
  shown: IndicativeQuantity;
  amount: number | null;
  unit: string;
}

/** "A cosa serve": one meal that uses the item. */
export interface ItemUse {
  slot_id: number;
  date: string;
  meal: 'lunch' | 'dinner';
  recipe_title: string;
  amounts: DisplayQuantity[];
  to_taste: boolean;
}

/** What was bought, for an item in the cart. */
export interface Purchase {
  cart_id: number;
  amount: number | null;
  unit: string | null;
  shown: IndicativeQuantity | null;
  tracked: boolean;
}

export interface ShoppingItem {
  key: string;
  label: string;
  name_en: string | null;
  ingredient_id: string | null;
  aisle: string;
  section: Section;
  quantity: IndicativeQuantity[];
  needed: IndicativeQuantity[];
  prefill: Prefill | null;
  uses: ItemUse[];
  manual_ids: number[];
  need_amount: number | null;
  units: PurchaseUnit[];
  purchase: Purchase | null;
}

export interface AisleGroup {
  aisle: string;
  items: ShoppingItem[];
}

export interface ShoppingList {
  check: ShoppingItem[];
  aisles: AisleGroup[];
  cart: ShoppingItem[];
  bulk_purchase: boolean;
}

export interface TypedQuantity {
  amount: number;
  unit: PurchaseUnit;
  pack_size?: number;
}

export type CheckAnswer = 'have' | 'to_buy';
