import { ChevronDown, Plus, Sparkles, X } from 'lucide-react';
import { useId, useState, type FormEvent, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';

import { Button, Chip, ChipButton, Input, useToast } from '../../components/ui';
import { cn } from '../../lib/cn';
import { useDebouncedValue } from '../../lib/useDebouncedValue';
import { useTags } from '../recipes/api';
import { useIngredientSearch, usePutWishes, useWeekWishes } from './api';
import {
  itemKey,
  MAX_INGREDIENT_TEXT,
  MAX_INGREDIENTS,
  MAX_TAG_CHIPS,
  MAX_WORD_LENGTH,
  MAX_WORDS,
  shortDate,
  shownName,
  splitWords,
  summary,
  tagChips,
} from './format';
import type { CatalogEntry, WeekWishes, WishIngredient } from './types';

const SEARCH_DEBOUNCE_MS = 200;

type Changes = Partial<Pick<WeekWishes, 'tags' | 'words' | 'ingredients'>>;

function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1 text-sm font-medium">{title}</legend>
      {children}
    </fieldset>
  );
}

/**
 * Chips of the tags of the recipe book: a tap adds or removes the wish. Only the most used
 * (and the selected ones) at first, on one row that scrolls sideways on the phone, so the
 * open row stays short whatever the tags (FIX-23); "Altri (N)", next to the title, shows
 * every other tag in place, wrapped, and "Meno" hides them again (FIX-21). On the phone the
 * wrapped list is about two and a half rows high and scrolls inside (the half row says there
 * is more), so the ingredient field and the plan actions stay on screen (FIX-24).
 */
function TagChips({ selected, onChange }: { selected: string[]; onChange: (tags: string[]) => void }) {
  const { t } = useTranslation('wishes');
  const tags = useTags();
  const titleId = useId();
  const listId = useId();
  const [expanded, setExpanded] = useState(false);
  const chips = tagChips(tags.data ?? [], selected, MAX_TAG_CHIPS, expanded);
  if (chips.tags.length === 0) return null;
  const toggle = (tag: string) =>
    onChange(selected.includes(tag) ? selected.filter((value) => value !== tag) : [...selected, tag]);
  return (
    <div role="group" aria-labelledby={titleId} className="flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2">
        <span id={titleId} className="text-sm font-medium">
          {t('tags.label')}
        </span>
        {chips.others > 0 && (
          <button
            type="button"
            aria-expanded={expanded}
            aria-controls={listId}
            onClick={() => setExpanded((value) => !value)}
            className="-mr-2 inline-flex min-h-touch shrink-0 items-center gap-1.5 rounded-full px-3 text-sm font-medium text-primary hover:bg-muted [&_svg]:size-4"
          >
            {expanded ? t('tags.less') : t('tags.more', { count: chips.others })}
            <ChevronDown aria-hidden className={cn('transition-transform', expanded && 'rotate-180')} />
          </button>
        )}
      </div>
      <ul
        id={listId}
        aria-label={t('tags.label')}
        className={cn(
          'flex gap-2',
          expanded
            ? 'max-h-[7.75rem] flex-wrap overflow-y-auto overscroll-contain md:max-h-none md:overflow-visible'
            : '-mx-4 overflow-x-auto px-4 pb-1 md:mx-0 md:flex-wrap md:px-0 md:pb-0',
        )}
      >
        {chips.tags.map((tag) => (
          <li key={tag} className="max-w-full shrink-0">
            <ChipButton selected={selected.includes(tag)} onClick={() => toggle(tag)}>
              {tag}
            </ChipButton>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** A chip to remove (words and ingredients chosen by hand). */
function RemovableChip({ label, onRemove }: { label: string; onRemove: () => void }) {
  const { t } = useTranslation('wishes');
  return (
    <ChipButton selected icon={<X aria-hidden />} aria-label={t('remove', { name: label })} onClick={onRemove}>
      {label}
    </ChipButton>
  );
}

/**
 * Free words ("pesce, al forno"): a field to add and chips to remove. The field comes first
 * here and in `Ingredients`, so the chosen wishes never push it down the screen (FIX-23).
 */
function Words({ words, onChange }: { words: string[]; onChange: (words: string[]) => void }) {
  const { t } = useTranslation('wishes');
  const [draft, setDraft] = useState('');
  const full = words.length >= MAX_WORDS;
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const next = splitWords([...words, draft]).slice(0, MAX_WORDS);
    setDraft('');
    if (next.length !== words.length) onChange(next);
  };
  return (
    <Group title={t('words.label')}>
      {!full && (
        <form onSubmit={submit} className="flex items-end gap-2">
          <Input
            className="flex-1"
            label={t('words.add')}
            hideLabel
            placeholder={t('words.placeholder')}
            value={draft}
            maxLength={MAX_WORD_LENGTH * 2}
            autoComplete="off"
            enterKeyHint="done"
            onChange={(event) => setDraft(event.target.value)}
          />
          <Button type="submit" variant="secondary" size="icon" aria-label={t('words.addButton')}>
            <Plus aria-hidden />
          </Button>
        </form>
      )}
      {words.length > 0 && (
        <ul aria-label={t('words.list')} className="flex flex-wrap gap-2">
          {words.map((word) => (
            <li key={word}>
              <RemovableChip label={word} onRemove={() => onChange(words.filter((value) => value !== word))} />
            </li>
          ))}
        </ul>
      )}
    </Group>
  );
}

/**
 * Ingredients to use: the ones chosen by hand (catalog search or text, removable) and the
 * ones from the pantry (expiring, fresh near the end of their shelf life), shown apart:
 * they come and go with the pantry, not with a tap here.
 */
function Ingredients({ wishes, onChange }: { wishes: WeekWishes; onChange: (items: WishIngredient[]) => void }) {
  const { t, i18n } = useTranslation('wishes');
  const language = i18n.language;
  const [text, setText] = useState('');
  const query = useDebouncedValue(text, SEARCH_DEBOUNCE_MS);
  const results = useIngredientSearch(query);
  const chosen = wishes.ingredients;
  const full = chosen.length >= MAX_INGREDIENTS;
  const typed = text.trim().replace(/\s+/g, ' ');

  const add = (item: WishIngredient) => {
    setText('');
    if (full || chosen.some((other) => other.key === item.key)) return;
    onChange([...chosen, item]);
  };
  const addEntry = (entry: CatalogEntry) =>
    add({ key: entry.id, ingredient_id: entry.id, text: '', name_it: entry.name_it, name_en: entry.name_en });
  const addText = () => {
    if (!typed) return;
    add({ key: itemKey(typed), ingredient_id: null, text: typed, name_it: typed, name_en: typed });
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    addText();
  };
  const items = typed && results.data ? results.data.filter((entry) => !chosen.some((c) => c.key === entry.id)) : [];

  return (
    <Group title={t('ingredients.label')}>
      {!full && (
        <form onSubmit={submit} className="flex flex-col gap-2">
          <div className="flex items-end gap-2">
            <Input
              className="flex-1"
              type="search"
              label={t('ingredients.add')}
              hideLabel
              placeholder={t('ingredients.placeholder')}
              value={text}
              maxLength={MAX_INGREDIENT_TEXT}
              autoComplete="off"
              enterKeyHint="done"
              onChange={(event) => setText(event.target.value)}
            />
            <Button
              type="submit"
              variant="secondary"
              size="icon"
              aria-label={typed ? t('ingredients.addText', { text: typed }) : t('ingredients.addButton')}
              disabled={!typed}
            >
              <Plus aria-hidden />
            </Button>
          </div>
          {items.length > 0 && (
            <ul aria-label={t('ingredients.results')} className="flex flex-wrap gap-2">
              {items.map((entry) => (
                <li key={entry.id}>
                  <ChipButton icon={<Plus aria-hidden />} onClick={() => addEntry(entry)}>
                    {shownName(entry, language)}
                  </ChipButton>
                </li>
              ))}
            </ul>
          )}
        </form>
      )}
      {(chosen.length > 0 || wishes.from_pantry.length > 0) && (
        <ul aria-label={t('ingredients.list')} className="flex flex-wrap gap-2">
          {chosen.map((item) => (
            <li key={item.key}>
              <RemovableChip
                label={shownName(item, language)}
                onRemove={() => onChange(chosen.filter((other) => other.key !== item.key))}
              />
            </li>
          ))}
          {wishes.from_pantry.map((item) => (
            <li key={item.key} className="flex">
              <Chip tone="warning" className="min-h-touch px-4 text-sm" data-testid="wish-from-pantry">
                {t(`ingredients.fromPantry.${item.reason}`, {
                  name: shownName(item, language),
                  date: shortDate(item.until, language),
                })}
              </Chip>
            </li>
          ))}
        </ul>
      )}
    </Group>
  );
}

/**
 * "Voglie della settimana" (PIANO.md §4.4), under the week navigation of the plan: one
 * short line with a summary, opened with a tap. Everything is optional; every change is
 * saved at once (no "Salva").
 */
export function WishesRow({ monday }: { monday: string }) {
  const { t, i18n } = useTranslation('wishes');
  const { toast } = useToast();
  const panelId = useId();
  const [open, setOpen] = useState(false);
  const wishes = useWeekWishes(monday);
  const put = usePutWishes(monday);
  const data = wishes.data?.week_start === monday ? wishes.data : undefined;
  const text = data ? summary(data, i18n.language) : '';

  const save = (changes: Changes) => {
    if (!data) return;
    put.mutate({ ...data, ...changes }, { onError: () => toast({ title: t('saveError'), tone: 'danger' }) });
  };

  return (
    <section className="mb-4 rounded-2xl border border-border/70 bg-surface" data-testid="wishes-row">
      <button
        type="button"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((value) => !value)}
        className="flex min-h-touch w-full items-center gap-3 rounded-2xl px-4 py-2 text-left"
      >
        <Sparkles aria-hidden className="size-5 shrink-0 text-primary" />
        <span className="shrink-0 font-medium">{t('title')}</span>
        <span className="min-w-0 flex-1 truncate text-sm text-muted-foreground">
          {data ? text || t('none') : ''}
        </span>
        <ChevronDown aria-hidden className={cn('size-5 shrink-0 transition-transform', open && 'rotate-180')} />
      </button>
      {open && (
        <div id={panelId} className="flex flex-col gap-4 border-t border-border px-4 pb-4 pt-3">
          {data ? (
            <>
              <p className="text-sm text-muted-foreground">{t('hint')}</p>
              <div className="flex flex-col gap-4 lg:grid lg:grid-cols-3 lg:items-start lg:gap-6">
                <TagChips selected={data.tags} onChange={(tags) => save({ tags })} />
                <Words words={data.words} onChange={(words) => save({ words })} />
                <Ingredients wishes={data} onChange={(ingredients) => save({ ingredients })} />
              </div>
            </>
          ) : (
            <p className="text-sm text-muted-foreground">{wishes.isError ? t('loadError') : t('common:loading')}</p>
          )}
        </div>
      )}
    </section>
  );
}
