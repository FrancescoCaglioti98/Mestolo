import { AlertTriangle, ExternalLink, Plus, Repeat2, UtensilsCrossed, X } from 'lucide-react';
import { useState, type FormEvent, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';

import { Button, ChipButton, Input, ServingsStepper, Sheet, Stepper } from '../../components/ui';
import { useGuestNames } from './api';
import { longMealRef, shortMealRef } from './format';
import { leftoverOrigins } from './leftovers';
import { RecipePicker } from './RecipePicker';
import type { Slot } from './types';
import type { PlanActions } from './usePlanActions';

/** At most this many names (the API limit) of this many characters. */
const MAX_GUEST_NAMES = 20;
const MAX_GUEST_NAME_LENGTH = 40;
/** Suggested names shown at once (the most used first). */
const SUGGESTIONS = 6;

function sameName(a: string, b: string): boolean {
  const key = (value: string) => value.normalize('NFD').replace(/\p{M}/gu, '').toLocaleLowerCase();
  return key(a) === key(b);
}

/** Optional names of the guests: chips to remove, a field to add, suggestions from the past. */
function GuestNames({ slot, onChange }: { slot: Slot; onChange: (names: string[]) => void }) {
  const { t } = useTranslation('plan');
  const names = slot.guest_names;
  const [draft, setDraft] = useState('');
  const known = useGuestNames();
  const suggestions = (known.data ?? []).filter((name) => !names.some((n) => sameName(n, name))).slice(0, SUGGESTIONS);
  const full = names.length >= MAX_GUEST_NAMES;

  const add = (name: string) => {
    const clean = name.trim().replace(/\s+/g, ' ');
    setDraft('');
    if (!clean || full || names.some((n) => sameName(n, clean))) return;
    onChange([...names, clean]);
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    add(draft);
  };

  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1 text-sm font-medium">{t('guests.label')}</legend>
      {names.length > 0 && (
        <ul aria-label={t('guests.list')} className="flex flex-wrap gap-2">
          {names.map((name) => (
            <li key={name}>
              <ChipButton
                selected
                icon={<X aria-hidden />}
                aria-label={t('guests.remove', { name })}
                onClick={() => onChange(names.filter((n) => n !== name))}
              >
                {name}
              </ChipButton>
            </li>
          ))}
        </ul>
      )}
      {!full && (
        <form onSubmit={submit} className="flex items-end gap-2">
          <Input
            className="flex-1"
            label={t('guests.add')}
            hideLabel
            placeholder={t('guests.placeholder')}
            value={draft}
            maxLength={MAX_GUEST_NAME_LENGTH}
            autoComplete="off"
            enterKeyHint="done"
            onChange={(event) => setDraft(event.target.value)}
          />
          <Button type="submit" variant="secondary" size="icon" aria-label={t('guests.addButton')}>
            <Plus aria-hidden />
          </Button>
        </form>
      )}
      {!full && suggestions.length > 0 && (
        <ul aria-label={t('guests.suggestions')} className="flex flex-wrap gap-2">
          {suggestions.map((name) => (
            <li key={name}>
              <ChipButton icon={<Plus aria-hidden />} aria-label={t('guests.suggest', { name })} onClick={() => add(name)}>
                {name}
              </ChipButton>
            </li>
          ))}
        </ul>
      )}
    </fieldset>
  );
}

function Section({ children }: { children: ReactNode }) {
  return <section className="flex flex-col gap-3 border-t border-border pt-4 first:border-t-0 first:pt-0">{children}</section>;
}

/** What the slot holds now (recipe or leftovers), with a link to the recipe and "Cambia". */
function CurrentMeal({ slot, onChange }: { slot: Slot; onChange: () => void }) {
  const { t, i18n } = useTranslation('plan');
  const recipe = slot.recipe;
  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="min-w-0 flex-1">
        <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
          {slot.kind === 'leftover' ? t('kind.leftover') : t('kind.recipe')}
        </p>
        <p className="break-words font-semibold">{recipe?.title}</p>
        {slot.kind === 'leftover' && slot.leftover_of && (
          <p className="text-sm text-muted-foreground">
            {t('sheet.leftoverFrom', { meal: shortMealRef(t, i18n.language, slot.leftover_of) })}
          </p>
        )}
      </div>
      {recipe && !recipe.deleted && (
        <Button asChild variant="ghost" className="px-3">
          <Link to={`/recipes/${recipe.id}`}>
            <ExternalLink aria-hidden />
            {t('sheet.openRecipe')}
          </Link>
        </Button>
      )}
      <Button variant="secondary" className="px-3" onClick={onChange}>
        <Repeat2 aria-hidden />
        {t('sheet.changeRecipe')}
      </Button>
    </div>
  );
}

/**
 * The slot sheet (PIANO.md §4.5): bottom sheet on the phone, side panel on the computer.
 * Only what the plan needs: recipe (same search as the list), leftovers, "libero",
 * "fuori", people with the guests' names, servings, "saltato". Every change is saved at
 * once (no "Salva"); choosing a recipe, leftovers, "libero", "fuori" or "togli" closes it.
 *
 * Not here on purpose: Proponimi drafts (T25) and the wishes (T23) live on the plan page.
 */
export function SlotSheet({
  slot,
  weekSlots,
  today,
  actions,
  onClose,
}: {
  slot: Slot | null;
  weekSlots: readonly Slot[];
  today: string;
  actions: PlanActions;
  onClose: () => void;
}) {
  const { t, i18n } = useTranslation('plan');
  const [picking, setPicking] = useState(false);
  const close = () => {
    setPicking(false);
    onClose();
  };

  return (
    <Sheet
      open={slot !== null}
      onOpenChange={(open) => !open && close()}
      title={slot ? longMealRef(t, i18n.language, slot) : ''}
    >
      {slot && <SlotSheetBody slot={slot} weekSlots={weekSlots} today={today} actions={actions} picking={picking} setPicking={setPicking} close={close} />}
    </Sheet>
  );
}

function SlotSheetBody({
  slot,
  weekSlots,
  today,
  actions,
  picking,
  setPicking,
  close,
}: {
  slot: Slot;
  weekSlots: readonly Slot[];
  today: string;
  actions: PlanActions;
  picking: boolean;
  setPicking: (value: boolean) => void;
  close: () => void;
}) {
  const { t, i18n } = useTranslation('plan');
  const hasMeal = slot.kind === 'recipe' || slot.kind === 'leftover';
  const showPicker = slot.kind === 'empty' || slot.kind === 'free' || slot.kind === 'out' || picking;
  const origins = slot.kind === 'empty' ? leftoverOrigins(slot, weekSlots, today) : [];
  const leftovers = slot.kind === 'recipe' && !slot.skipped ? slot.leftovers : null;
  const update = actions.update.bind(null, slot);

  return (
    <div className="flex flex-col gap-4">
      {slot.leftover_issue && (
        <Section>
          <div role="alert" className="flex flex-col gap-3 rounded-2xl bg-warning-soft p-3 text-warning">
            <p className="flex items-start gap-2 text-sm font-medium">
              <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0" />
              {t(`issue.${slot.leftover_issue}`)}
            </p>
            <p className="text-sm">{t('issue.help')}</p>
            <Button variant="secondary" className="self-start" onClick={() => update({ kind: 'empty' }, close)}>
              {t('issue.clear')}
            </Button>
          </div>
        </Section>
      )}

      <Section>
        {hasMeal && <CurrentMeal slot={slot} onChange={() => setPicking(!picking)} />}
        {showPicker && <RecipePicker disabled={actions.busy} onPick={(recipeId) => update({ recipe_id: recipeId }, close)} />}
      </Section>

      {origins.length > 0 && (
        <Section>
          <h3 id="leftover-origins" className="text-sm font-medium">
            {t('sheet.leftoversFrom')}
          </h3>
          <ul aria-labelledby="leftover-origins" className="flex flex-col gap-1">
            {origins.map((origin) => (
              <li key={origin.id}>
                <Button
                  variant="secondary"
                  className="w-full justify-start"
                  disabled={actions.busy}
                  onClick={() => actions.putLeftovers(origin, slot.id, close)}
                >
                  <UtensilsCrossed aria-hidden />
                  <span className="min-w-0 truncate">
                    {t('sheet.leftoverOption', {
                      title: origin.recipe?.title ?? '',
                      meal: shortMealRef(t, i18n.language, origin),
                    })}
                  </span>
                </Button>
              </li>
            ))}
          </ul>
        </Section>
      )}

      {slot.kind !== 'free' && slot.kind !== 'out' && (
        <Section>
          <Stepper
            value={slot.people}
            onChange={(people) => update({ people })}
            label={t('people.label')}
            valueText={t('slot.people', { count: slot.people })}
            decreaseLabel={t('people.decrease')}
            increaseLabel={t('people.increase')}
            className="self-start"
          />
          <GuestNames slot={slot} onChange={(names) => update({ guest_names: names })} />
          {slot.kind === 'recipe' && (
            <div className="flex flex-col gap-1">
              <span className="text-sm font-medium">{t('servings.label')}</span>
              <ServingsStepper value={slot.servings} onChange={(servings) => update({ servings })} className="self-start" />
            </div>
          )}
        </Section>
      )}

      {leftovers && leftovers.spare_servings > 0 && (
        <Section>
          <p className="text-sm">{t('leftovers.spare', { count: leftovers.spare_servings })}</p>
          {leftovers.target ? (
            <Button
              variant="secondary"
              className="self-start"
              disabled={actions.busy}
              onClick={() => actions.putLeftovers(slot, undefined, close)}
            >
              <UtensilsCrossed aria-hidden />
              {t('leftovers.putTo', { meal: shortMealRef(t, i18n.language, leftovers.target) })}
            </Button>
          ) : (
            <p className="text-sm text-muted-foreground">{t('leftovers.noTarget')}</p>
          )}
        </Section>
      )}

      {(slot.can_skip || slot.skipped) && (
        <Section>
          <ChipButton
            selected={slot.skipped}
            className="self-start"
            onClick={() => update({ skipped: !slot.skipped })}
          >
            {t('skip.mark')}
          </ChipButton>
          <p className="text-sm text-muted-foreground">{slot.skipped ? t('skip.skippedHint') : t('skip.hint')}</p>
        </Section>
      )}

      <Section>
        <div role="group" aria-label={t('sheet.kinds')} className="flex flex-wrap gap-2">
          <ChipButton
            selected={slot.kind === 'free'}
            disabled={actions.busy}
            onClick={() => update({ kind: slot.kind === 'free' ? 'empty' : 'free' }, close)}
          >
            {t('kind.free')}
          </ChipButton>
          <ChipButton
            selected={slot.kind === 'out'}
            disabled={actions.busy}
            onClick={() => update({ kind: slot.kind === 'out' ? 'empty' : 'out' }, close)}
          >
            {t('kind.out')}
          </ChipButton>
          {hasMeal && (
            <Button variant="ghost" disabled={actions.busy} onClick={() => update({ kind: 'empty' }, close)}>
              {t('sheet.clear')}
            </Button>
          )}
        </div>
        <p className="text-sm text-muted-foreground">{t('sheet.kindsHint')}</p>
      </Section>
    </div>
  );
}
