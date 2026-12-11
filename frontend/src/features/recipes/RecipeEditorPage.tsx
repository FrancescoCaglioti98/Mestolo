import { Check, ImagePlus, Plus, Search, Trash2, X } from 'lucide-react';
import { useEffect, useId, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useParams } from 'react-router-dom';

import {
  Button,
  ChipButton,
  EmptyState,
  Input,
  PageHeader,
  ServingsStepper,
  Sheet,
  Skeleton,
  Textarea,
  useToast,
} from '../../components/ui';
import { cn } from '../../lib/cn';
import { useDebouncedValue } from '../../lib/useDebouncedValue';
import {
  errorCode,
  useCatalogSearch,
  useCategories,
  useParsePreview,
  useRecipe,
  useSaveAlias,
  useSaveRecipe,
  useTags,
  type PhotoChange,
} from './api';
import {
  addTag,
  EMPTY_FORM,
  formOfRecipe,
  toRecipeInput,
  validateForm,
  type FormErrors,
  type RecipeFormValues,
} from './form';
import { groupBySection, ingredientName, writtenQuantity } from './format';
import { BackToRecipes } from './RecipeDetailPage';
import { DIFFICULTIES, type ParsedLine } from './types';

/** Pause after typing before the live preview asks the server (no continuous polling). */
const PREVIEW_DEBOUNCE_MS = 400;
const SEARCH_DEBOUNCE_MS = 250;

/** A group of chips that picks one value (category, difficulty). */
function ChoiceChips<T extends string>({
  label,
  options,
  value,
  onChange,
  optionLabel,
  error,
  allowNone = false,
}: {
  label: string;
  options: readonly T[];
  value: T | null;
  onChange: (value: T | null) => void;
  optionLabel: (value: T) => string;
  error?: string;
  /** Tapping the selected chip again clears the choice. */
  allowNone?: boolean;
}) {
  const labelId = useId();
  return (
    <div className="flex flex-col gap-1.5">
      <span id={labelId} className="text-sm font-medium">
        {label}
      </span>
      <div role="group" aria-labelledby={labelId} className="flex flex-wrap gap-2">
        {options.map((option) => (
          <ChipButton
            key={option}
            selected={value === option}
            onClick={() => onChange(value === option && allowNone ? null : option)}
          >
            {optionLabel(option)}
          </ChipButton>
        ))}
      </div>
      {error && <p className="text-sm text-danger">{error}</p>}
    </div>
  );
}

function TagsField({
  tags,
  onChange,
  pending,
  onPending,
}: {
  tags: string[];
  onChange: (tags: string[]) => void;
  pending: string;
  onPending: (text: string) => void;
}) {
  const { t } = useTranslation('recipes');
  const known = useTags();
  const typed = pending.trim().toLocaleLowerCase();
  const suggestions = (known.data ?? [])
    .filter((tag) => !tags.includes(tag) && (typed === '' || tag.startsWith(typed)))
    .slice(0, 8);
  const commit = () => {
    onChange(addTag(tags, pending));
    onPending('');
  };
  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'Enter' || event.key === ',') {
      event.preventDefault(); // never submit the form from the tag field
      commit();
    }
  };
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1.5 text-sm font-medium">{t('editor.tags')}</legend>
      {tags.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {tags.map((tag) => (
            <ChipButton
              key={tag}
              selected
              aria-label={t('editor.removeTag', { tag })}
              icon={<X aria-hidden />}
              onClick={() => onChange(tags.filter((other) => other !== tag))}
            >
              {tag}
            </ChipButton>
          ))}
        </div>
      )}
      <div className="flex items-start gap-2">
        <Input
          label={t('editor.tagInput')}
          hideLabel
          placeholder={t('editor.tagInput')}
          hint={t('editor.tagHint')}
          value={pending}
          onChange={(event) => onPending(event.target.value)}
          onKeyDown={onKeyDown}
          maxLength={40}
          enterKeyHint="done"
          className="flex-1"
        />
        <Button variant="secondary" size="icon" aria-label={t('editor.addTag')} onClick={commit}>
          <Plus aria-hidden />
        </Button>
      </div>
      {suggestions.length > 0 && (
        <div role="group" aria-label={t('editor.suggestedTags')} className="flex flex-wrap gap-2">
          {suggestions.map((tag) => (
            <ChipButton
              key={tag}
              icon={<Plus aria-hidden />}
              onClick={() => {
                onChange(addTag(tags, tag));
                onPending('');
              }}
            >
              {tag}
            </ChipButton>
          ))}
        </div>
      )}
    </fieldset>
  );
}

function PhotoField({
  currentUrl,
  photo,
  onChange,
}: {
  currentUrl: string | null;
  photo: PhotoChange;
  onChange: (photo: PhotoChange) => void;
}) {
  const { t } = useTranslation('recipes');
  const inputId = useId();
  const shown =
    photo.kind === 'remove' ? null : photo.kind === 'keep' ? currentUrl : photo.previewUrl;

  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1.5 text-sm font-medium">{t('editor.photo')}</legend>
      {shown && (
        <img
          src={shown}
          alt={t('editor.photoPreview')}
          className="aspect-video w-full max-w-sm rounded-2xl bg-muted object-cover"
        />
      )}
      <div className="flex flex-wrap gap-2">
        <input
          id={inputId}
          type="file"
          accept="image/jpeg,image/png,image/webp,image/gif"
          className="peer sr-only"
          onChange={(event) => {
            const chosen = event.target.files?.[0];
            if (chosen) onChange({ kind: 'set', file: chosen, previewUrl: URL.createObjectURL(chosen) });
            event.target.value = '';
          }}
        />
        <Button asChild variant="secondary" className="cursor-pointer peer-focus-visible:ring-2 peer-focus-visible:ring-ring">
          <label htmlFor={inputId}>
            <ImagePlus aria-hidden />
            {shown ? t('editor.changePhoto') : t('editor.choosePhoto')}
          </label>
        </Button>
        {shown && (
          <Button variant="ghost" onClick={() => onChange(currentUrl ? { kind: 'remove' } : { kind: 'keep' })}>
            <Trash2 aria-hidden />
            {t('editor.removePhoto')}
          </Button>
        )}
      </div>
    </fieldset>
  );
}

/** Sheet to choose another catalog entry (or none) for a line: it becomes an alias. */
function CorrectionSheet({ line, onClose }: { line: ParsedLine | null; onClose: () => void }) {
  const { t, i18n } = useTranslation('recipes');
  const { toast } = useToast();
  const [text, setText] = useState('');
  const q = useDebouncedValue(text, SEARCH_DEBOUNCE_MS);
  const results = useCatalogSearch(q.trim(), line !== null);
  const saveAlias = useSaveAlias();
  const lineText = line?.raw_text ?? '';

  const choose = (ingredientId: string | null) => {
    if (!line) return;
    saveAlias.mutate(
      { line: line.raw_text, ingredient_id: ingredientId },
      {
        onSuccess: () => {
          toast({ title: t('correct.saved'), tone: 'success' });
          setText('');
          onClose();
        },
        onError: (error) => {
          const code = errorCode(error);
          toast({ title: code === 'line_without_name' ? t('correct.line_without_name') : t('correct.error'), tone: 'danger' });
        },
      },
    );
  };

  return (
    <Sheet
      open={line !== null}
      onOpenChange={(open) => {
        if (!open) {
          setText('');
          onClose();
        }
      }}
      title={t('correct.title', { line: lineText })}
      description={t('correct.description')}
    >
      <div className="flex flex-col gap-3">
        <div className="relative">
          <Search aria-hidden className="pointer-events-none absolute left-3.5 top-3 size-5 text-muted-foreground" />
          <Input
            label={t('correct.search')}
            hideLabel
            type="search"
            placeholder={t('correct.search')}
            value={text}
            onChange={(event) => setText(event.target.value)}
            className="[&_input]:pl-10"
            maxLength={100}
          />
        </div>
        <ul className="flex flex-col gap-1" aria-busy={results.isFetching || undefined}>
          <li>
            <Button
              variant="ghost"
              className="w-full justify-start text-muted-foreground"
              disabled={saveAlias.isPending}
              onClick={() => choose(null)}
            >
              {t('correct.none')}
            </Button>
          </li>
          {(results.data ?? []).map((ingredient) => {
            const current = ingredient.id === line?.ingredient_id;
            return (
              <li key={ingredient.id}>
                <Button
                  variant="ghost"
                  className={cn('w-full justify-start', current && 'bg-accent text-accent-foreground')}
                  disabled={saveAlias.isPending}
                  onClick={() => choose(ingredient.id)}
                >
                  {current && <Check aria-hidden />}
                  <span className="truncate">{ingredientName(ingredient, i18n.language)}</span>
                  {current && <span className="text-sm font-normal">· {t('correct.current')}</span>}
                </Button>
              </li>
            );
          })}
        </ul>
        {results.data?.length === 0 && <p className="text-sm text-muted-foreground">{t('correct.noResults')}</p>}
      </div>
    </Sheet>
  );
}

function PreviewLine({ line, onCorrect }: { line: ParsedLine; onCorrect: () => void }) {
  const { t, i18n } = useTranslation(['recipes', 'quantity']);
  const amount = writtenQuantity(t, line.quantity, line.unit, i18n.language) ?? line.note;
  const name = line.ingredient ? ingredientName(line.ingredient, i18n.language) : t('recipes:editor.unrecognized');
  return (
    <li className="flex items-center gap-2 border-b border-border/60 py-1 last:border-0">
      <span className="w-20 shrink-0 text-sm tabular-nums text-muted-foreground">{amount}</span>
      <div className="flex min-w-0 flex-1 flex-col">
        <Button
          variant="ghost"
          aria-label={t('recipes:editor.correct', { line: line.raw_text })}
          className={cn(
            '-ml-2 justify-start self-start px-2 text-left',
            line.ingredient ? 'text-foreground' : 'text-warning',
          )}
          onClick={onCorrect}
        >
          {name}
        </Button>
        <span className="truncate text-xs text-muted-foreground">{line.raw_text}</span>
      </div>
    </li>
  );
}

/** Pasted ingredients with the live preview of the recognition, line by line. */
function IngredientsField({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  const { t } = useTranslation('recipes');
  const text = useDebouncedValue(value, PREVIEW_DEBOUNCE_MS);
  const preview = useParsePreview(text);
  const [correcting, setCorrecting] = useState<ParsedLine | null>(null);
  const lines = value.trim() === '' ? [] : (preview.data ?? []);
  const updating = value.trim() !== '' && (text !== value || preview.isFetching);

  return (
    <div className="grid gap-4 md:grid-cols-2">
      <Textarea
        label={t('editor.ingredients')}
        hint={t('editor.ingredientsHint')}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        rows={12}
        maxLength={20_000}
        spellCheck={false}
      />
      <section aria-labelledby="preview-title" className="flex flex-col gap-2 rounded-2xl bg-muted/50 p-4">
        <div className="flex items-baseline justify-between gap-2">
          <h2 id="preview-title" className="text-sm font-semibold">
            {t('editor.preview')}
          </h2>
          <span aria-live="polite" className="text-xs text-muted-foreground">
            {updating ? t('editor.previewUpdating') : ''}
          </span>
        </div>
        {lines.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            {preview.isError ? t('editor.previewError') : t('editor.previewEmpty')}
          </p>
        ) : (
          <>
            <p className="text-xs text-muted-foreground">{t('editor.previewHint')}</p>
            <div className={cn('flex flex-col gap-3', updating && 'opacity-60')}>
              {groupBySection(lines).map((section, index) => (
                <div key={`${index}-${section.group}`}>
                  {section.group && <h3 className="text-sm font-semibold">{section.group}</h3>}
                  <ul>
                    {section.items.map((line, position) => (
                      <PreviewLine
                        key={`${position}-${line.raw_text}`}
                        line={line}
                        onCorrect={() => setCorrecting(line)}
                      />
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          </>
        )}
      </section>
      <CorrectionSheet line={correcting} onClose={() => setCorrecting(null)} />
    </div>
  );
}

export interface RecipeFormProps {
  /** Starting values (an empty recipe, a saved one, or the draft of an import, T12). */
  initial: RecipeFormValues;
  /** The recipe being edited; `undefined` = a new recipe (`POST`). */
  recipeId?: number;
  /** Photo of the recipe being edited. */
  photoUrl?: string | null;
  /** Where "Annulla" goes. */
  cancelTo: string;
  /** The image downloaded by the import from a link (T12): the photo unless changed. */
  importedPhoto?: { token: string; previewUrl: string };
}

/**
 * The recipe editor (PIANO.md §4.1): designed for the computer, usable on the phone.
 * Ingredients and steps are pasted as text (sections with `## Nome`, `Per …:`),
 * the recognition is previewed live and can be corrected line by line. Saving
 * creates or replaces the recipe, then applies the photo change, and opens the
 * recipe page. The import from a link (T12) reuses it as its preview.
 */
export function RecipeForm({ initial, recipeId, photoUrl = null, cancelTo, importedPhoto }: RecipeFormProps) {
  const { t } = useTranslation('recipes');
  const navigate = useNavigate();
  const { toast } = useToast();
  const categories = useCategories();
  const save = useSaveRecipe();
  const [values, setValues] = useState<RecipeFormValues>(initial);
  const [pendingTag, setPendingTag] = useState('');
  const [photo, setPhotoState] = useState<PhotoChange>(
    importedPhoto ? { kind: 'imported', ...importedPhoto } : { kind: 'keep' },
  );
  const previewUrl = useRef<string | null>(null);
  const setPhoto = (next: PhotoChange) => {
    if (previewUrl.current) URL.revokeObjectURL(previewUrl.current);
    previewUrl.current = next.kind === 'set' ? next.previewUrl : null;
    setPhotoState(next);
  };
  useEffect(
    () => () => {
      if (previewUrl.current) URL.revokeObjectURL(previewUrl.current);
    },
    [],
  );
  const [errors, setErrors] = useState<FormErrors>({});
  const formRef = useRef<HTMLFormElement>(null);

  const set = <K extends keyof RecipeFormValues>(key: K, value: RecipeFormValues[K]) =>
    setValues((current) => ({ ...current, [key]: value }));
  const errorText = (field: keyof FormErrors) => (errors[field] ? t(`editor.${errors[field]}`) : undefined);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (save.isPending) return;
    const found = validateForm(values);
    setErrors(found);
    if (Object.keys(found).length > 0) {
      formRef.current?.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
      return;
    }
    save.mutate(
      { id: recipeId, input: toRecipeInput(values, pendingTag), photo },
      {
        onSuccess: ({ recipe, photoError }) => {
          if (photoError) {
            toast({
              title: t('photoErrors.savedWithout'),
              description: t(`photoErrors.${photoError}`, { defaultValue: t('photoErrors.photo_failed') }),
              tone: 'danger',
            });
          } else {
            toast({ title: t('editor.saved'), tone: 'success' });
          }
          navigate(`/recipes/${recipe.id}`, { replace: true });
        },
        onError: () => toast({ title: t('editor.saveError'), tone: 'danger' }),
      },
    );
  };

  const categoryOptions = useMemo(() => categories.data ?? [], [categories.data]);

  return (
    <form ref={formRef} onSubmit={submit} noValidate className="flex flex-col gap-6">
      <Input
        label={t('editor.title')}
        value={values.title}
        onChange={(event) => set('title', event.target.value)}
        error={errorText('title')}
        maxLength={200}
        autoComplete="off"
      />
      <ChoiceChips
        label={t('editor.category')}
        options={categoryOptions}
        value={values.category}
        onChange={(category) => set('category', category)}
        optionLabel={(category) => t(`categories.${category}`)}
        error={errorText('category')}
      />
      <TagsField
        tags={values.tags}
        onChange={(tags) => set('tags', tags)}
        pending={pendingTag}
        onPending={setPendingTag}
      />
      <div className="grid gap-6 md:grid-cols-2">
        <div className="flex flex-col gap-1.5">
          <span className="text-sm font-medium">{t('editor.servings')}</span>
          <ServingsStepper value={values.servings} onChange={(servings) => set('servings', servings)} className="self-start" />
        </div>
        <ChoiceChips
          label={t('editor.difficulty')}
          options={DIFFICULTIES}
          value={values.difficulty}
          onChange={(difficulty) => set('difficulty', difficulty)}
          optionLabel={(difficulty) => t(`difficulty.${difficulty}`)}
          allowNone
        />
        <Input
          label={t('editor.prep')}
          inputMode="numeric"
          value={values.prep_min}
          onChange={(event) => set('prep_min', event.target.value)}
          error={errorText('prep_min')}
          maxLength={4}
        />
        <Input
          label={t('editor.cook')}
          inputMode="numeric"
          value={values.cook_min}
          onChange={(event) => set('cook_min', event.target.value)}
          error={errorText('cook_min')}
          maxLength={4}
        />
      </div>
      <PhotoField currentUrl={photoUrl} photo={photo} onChange={setPhoto} />
      <IngredientsField value={values.ingredients_text} onChange={(text) => set('ingredients_text', text)} />
      <Textarea
        label={t('editor.steps')}
        hint={t('editor.stepsHint')}
        value={values.steps_text}
        onChange={(event) => set('steps_text', event.target.value)}
        rows={10}
        maxLength={50_000}
      />
      <Textarea
        label={t('editor.notes')}
        value={values.notes}
        onChange={(event) => set('notes', event.target.value)}
        rows={3}
        maxLength={10_000}
      />
      {/* Always reachable: pinned above the bottom bar on the phone. */}
      <div className="sticky bottom-[calc(4.25rem_+_env(safe-area-inset-bottom))] z-10 -mx-4 flex justify-end gap-2 border-t border-border bg-background/95 px-4 py-3 backdrop-blur md:bottom-0 md:mx-0 md:px-0">
        <Button asChild variant="ghost">
          <Link to={cancelTo}>{t('editor.cancel')}</Link>
        </Button>
        <Button type="submit" loading={save.isPending}>
          {t('editor.save')}
        </Button>
      </div>
    </form>
  );
}

function EditRecipe({ id }: { id: number }) {
  const { t } = useTranslation('recipes');
  const recipe = useRecipe(id, null);
  if (recipe.isError && !recipe.data) {
    return <EmptyState title={t('editor.loadError')} />;
  }
  if (!recipe.data) {
    return (
      <div aria-busy="true" className="flex flex-col gap-4">
        <span className="sr-only">{t('common:loading')}</span>
        <Skeleton className="h-11 w-full" />
        <Skeleton className="h-40 w-full" />
      </div>
    );
  }
  // The form keeps its own values from the first answer (`useState(initial)`): a
  // refetch (e.g. after a correction of a line) never overwrites what is being typed.
  return (
    <RecipeForm
      key={id}
      initial={formOfRecipe(recipe.data)}
      recipeId={id}
      photoUrl={recipe.data.photo_url}
      cancelTo={`/recipes/${id}`}
    />
  );
}

/** `/recipes/new` and `/recipes/:id/edit`. */
export function RecipeEditorPage() {
  const { t } = useTranslation('recipes');
  const param = useParams().id;
  const id = param === undefined ? undefined : Number(param);
  return (
    <div className="flex flex-col">
      <BackToRecipes />
      <PageHeader title={id === undefined ? t('editor.newTitle') : t('editor.editTitle')} />
      {id === undefined ? <RecipeForm initial={EMPTY_FORM} cancelTo="/recipes" /> : <EditRecipe id={id} />}
    </div>
  );
}
