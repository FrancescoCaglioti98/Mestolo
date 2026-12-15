/**
 * Shared locators of the wishes row (T23, FIX-21, FIX-23) for the specs that open it.
 */
import { t } from './i18n';

/** Accessible name of the "Altri (N)" chip of the tag list, whatever N is. */
export const MORE_TAGS = new RegExp(
  `^${t('wishes:tags.more', { count: '__N__' }).replace(/[()]/g, '\\$&').replace('__N__', '\\d+')}$`,
);
