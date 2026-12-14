/** Types of the barcode API (docs/API.md, "Codice a barre (T32)"). */
import type { CatalogEntry, ProductUnit } from '../pantry/types';

/** `GET /api/barcodes/{code}`: what the product is (cache, then Open Food Facts). */
export interface BarcodeLookup {
  barcode: string;
  status: 'found' | 'unknown';
  /** The Open Food Facts name, or the one the user typed for this code. */
  name: string | null;
  /** The catalog entry recognized (or chosen last time), `null` if none. */
  ingredient: CatalogEntry | null;
  /** The package, only in a unit the product can take: prefilled, editable. */
  quantity: { amount: number; unit: ProductUnit } | null;
}
