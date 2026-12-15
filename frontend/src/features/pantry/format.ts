/**
 * Display helpers of the pantry (pure, no React). The estimate is computed by the server
 * (`app/domain/pantry.py`): here we only choose words, chips and units to show.
 */
import type { TFunction } from 'i18next';

import type { ChipTone } from '../../components/ui';
import { ApiError } from '../../lib/api';
import { formatQuantity } from '../../lib/quantity';
import { parseDay } from '../../lib/today';
import type { CatalogEntry, PantryItem, ProductUnit, QuantityUnit, ShownEstimate } from './types';

/** The name of a product in the UI language, with a capital letter (text products are lowercase). */
export function productName(item: { name_it: string; name_en: string }, language: string): string {
  const name = language.startsWith('en') ? item.name_en : item.name_it;
  return name.charAt(0).toLocaleUpperCase(language) + name.slice(1);
}

/**
 * The estimate in words: "circa 130 g", or "meno di ½" when it is below the first step.
 * The server already rounded it down (never more than the estimate, FIX-20): no rounding here.
 */
export function shownEstimate(t: TFunction, shown: ShownEstimate, language: string): string {
  const quantity = formatQuantity(t, shown, language);
  return t(shown.below ? 'pantry:below' : 'pantry:about', { quantity });
}

/** Key of `pantry:state.*` and tone of the state chip of a product. */
export interface StateChip {
  key: 'finished' | 'runningLow' | 'low' | 'uncertain' | 'unknown' | 'check' | 'atHome' | 'ok';
  tone: ChipTone;
}

/**
 * The chip of a product. Only an explicit answer gives "Finito"; a product the estimate
 * no longer trusts says "Da controllare" even when its status is still "in casa"/"ok"
 * (low confidence: it will be in "Controlla prima di uscire").
 */
export function stateChip(item: PantryItem): StateChip {
  if (item.status === 'finito') return { key: 'finished', tone: 'danger' };
  if (item.stock_state === 'running_low') return { key: 'runningLow', tone: 'warning' };
  if (item.status === 'basso') return { key: 'low', tone: 'warning' };
  if (item.status === 'incerto') return { key: 'uncertain', tone: 'warning' };
  if (item.status === 'sconosciuto') return { key: 'unknown', tone: 'neutral' };
  if (item.confidence === 'low') return { key: 'check', tone: 'warning' };
  return item.status === 'in_casa' ? { key: 'atHome', tone: 'success' } : { key: 'ok', tone: 'success' };
}

/** True when the expiry date is before `today` (both `YYYY-MM-DD`). */
export function isExpired(item: PantryItem, today: string): boolean {
  return item.expires_on !== null && item.expires_on < today;
}

/** A `YYYY-MM-DD` day, short: "12 feb". */
export function formatShortDay(day: string, language: string): string {
  return new Intl.DateTimeFormat(language, { day: 'numeric', month: 'short' }).format(parseDay(day));
}

/**
 * Units offered for a quantity typed by the user ("pezzi, peso, confezioni", §4.8):
 * - a catalog entry: its unit, pieces when a piece has a known weight, usual packs;
 * - a product of the pantry: its unit and usual packs;
 * - free text: pieces, grams, millilitres (the first quantity decides the unit).
 */
export function catalogUnits(entry: CatalogEntry): QuantityUnit[] {
  const units: QuantityUnit[] = [entry.default_unit];
  if (entry.default_unit !== 'piece' && entry.piece_weight_g) units.push('piece');
  if (entry.usual_package) units.push('pack');
  return units;
}

export function productUnits(item: Pick<PantryItem, 'unit' | 'usual_package'>): QuantityUnit[] {
  return item.usual_package ? [item.unit, 'pack'] : [item.unit];
}

export const TEXT_UNITS: readonly QuantityUnit[] = ['piece', 'g', 'ml'] satisfies ProductUnit[];

/** A typed amount: a positive number with "," or "." as decimal mark, or `null`. */
export function parseAmount(text: string): number | null {
  const value = Number(text.trim().replace(',', '.'));
  return text.trim() !== '' && Number.isFinite(value) && value > 0 ? value : null;
}

/** The message of a failed save: a known error code, or a generic one. */
export function saveErrorMessage(error: unknown, t: (key: string) => string): string {
  if (error instanceof ApiError) {
    const code = (error.body as { detail?: { code?: unknown } } | null)?.detail?.code;
    if (code === 'quantity_not_convertible') return t('pantry:errors.quantity_not_convertible');
  }
  return t('pantry:saveError');
}
