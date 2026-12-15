/** Types of the pantry API (docs/API.md, "Dispensa (T31)"). */
import type { DisplayQuantity } from '../../lib/quantity';

export type PantryTab = 'fresh' | 'stock' | 'long_life';
export const PANTRY_TABS: readonly PantryTab[] = ['fresh', 'stock', 'long_life'];

export type ProductKind = 'fresh' | 'long_life';
export type ProductUnit = 'g' | 'ml' | 'piece';
/** Units of a quantity typed by the user: the product units plus usual packs. */
export type QuantityUnit = ProductUnit | 'pack';

/** Fresh: `in_casa|incerto|finito|sconosciuto`; long-life: `ok|basso|finito|sconosciuto`. */
export type PantryStatus = 'in_casa' | 'incerto' | 'finito' | 'sconosciuto' | 'ok' | 'basso';

/**
 * The estimate as the page shows it: rounded **down** by the server (FIX-20, never more
 * than `amount`); `below` = the estimate is positive but less than this first step.
 */
export interface ShownEstimate extends DisplayQuantity {
  below: boolean;
}

export interface PantryItem {
  item_key: string;
  ingredient_id: string | null;
  name_it: string;
  name_en: string;
  tab: PantryTab;
  kind: ProductKind;
  is_stock: boolean;
  unit: ProductUnit;
  amount: number | null;
  shown: ShownEstimate | null;
  level: number | null;
  confidence: 'high' | 'medium' | 'low';
  status: PantryStatus;
  stock_state: 'ok' | 'running_low' | 'finished';
  answer: 'to_buy' | 'finished' | null;
  reasons: string[];
  expires_on: string | null;
  expiring_soon: boolean;
  last_purchase_on: string | null;
  usual_package: { amount: number; unit: string } | null;
}

export interface ProposalItem {
  ingredient_id: string;
  name_it: string;
  name_en: string;
}

export interface PantryData {
  fresh: PantryItem[];
  stock: PantryItem[];
  long_life: PantryItem[];
  stock_proposal: { open: boolean; items: ProposalItem[] };
}

export interface TypedQuantity {
  amount: number;
  unit: QuantityUnit;
}

/** Body of `POST /api/pantry/products` ("Aggiungi"). */
export interface AddProductInput {
  ingredient_id?: string;
  label?: string;
  quantity?: TypedQuantity;
  expires_on?: string;
}

/** The answers of the product sheet (`POST /api/pantry/product/events`). */
export type PantryAnswer = 'finished' | 'have' | 'running_low';

export interface PantryEventInput {
  type: PantryAnswer | 'manual_set';
  quantity?: TypedQuantity;
}

/** Body of `PATCH /api/pantry/product`. */
export interface ProductPatch {
  is_stock?: boolean;
  kind?: ProductKind;
  expires_on?: string | null;
}

/** A catalog entry from `GET /api/ingredients?q=` (the fields the pantry uses). */
export interface CatalogEntry {
  id: string;
  name_it: string;
  name_en: string;
  default_unit: ProductUnit;
  piece_weight_g: number | null;
  usual_package: { amount: number; unit: string } | null;
}
