import { useId, useState, type FormEvent, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';

import { ChipButton, Input, Sheet, Skeleton, Stepper } from '../../components/ui';
import { SUPPORTED_LANGUAGES } from '../../lib/i18n';
import { useSettings, useUpdateSettings, type Settings } from './api';

/**
 * The settings menu of the navigation bar (PIANO.md §5.1: a menu, not a section):
 * people at home, language and, only when the server has the Bring! credentials,
 * the Bring! list. Every change is saved at once (no "Salva" button). Bottom sheet
 * on phones, side panel on computers.
 */
export function SettingsMenu({ trigger }: { trigger: ReactNode }) {
  const { t } = useTranslation('settings');
  return (
    <Sheet trigger={trigger} title={t('menu.title')}>
      <SettingsForm />
    </Sheet>
  );
}

function SettingsForm() {
  const { t } = useTranslation(['settings', 'common']);
  const settings = useSettings();
  if (settings.data === undefined) {
    if (settings.isError) {
      return (
        <p role="alert" className="text-sm text-danger">
          {t('settings:loadError')}
        </p>
      );
    }
    return (
      <div aria-busy="true" className="flex flex-col gap-4">
        <span className="sr-only">{t('common:loading')}</span>
        <Skeleton className="h-16 w-full" />
        <Skeleton className="h-16 w-full" />
      </div>
    );
  }
  return <SettingsFields settings={settings.data} />;
}

function Field({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="flex flex-col gap-2">
      <div>
        <h3 id={id} className="text-sm font-semibold">
          {title}
        </h3>
        {hint && <p className="text-sm text-muted-foreground">{hint}</p>}
      </div>
      {children}
    </section>
  );
}

function SettingsFields({ settings }: { settings: Settings }) {
  const { t } = useTranslation('settings');
  const update = useUpdateSettings();
  return (
    <div className="flex flex-col gap-6">
      <Field title={t('household.label')} hint={t('household.hint')}>
        <Stepper
          className="self-start"
          value={settings.household_size}
          onChange={(household_size) => update.mutate({ household_size })}
          label={t('household.label')}
          valueText={t('household.count', { count: settings.household_size })}
          decreaseLabel={t('household.decrease')}
          increaseLabel={t('household.increase')}
        />
      </Field>
      <Field title={t('language.label')}>
        <div role="group" aria-label={t('language.label')} className="flex flex-wrap gap-2">
          {SUPPORTED_LANGUAGES.map((language) => (
            <ChipButton
              key={language}
              lang={language}
              selected={settings.language === language}
              onClick={() => {
                if (settings.language !== language) update.mutate({ language });
              }}
            >
              {t(`language.${language}`)}
            </ChipButton>
          ))}
        </div>
      </Field>
      {settings.bring_available && (
        <BringListField
          // A new saved value (from the server) resets the field.
          key={settings.bring_list ?? ''}
          saved={settings.bring_list}
          onSave={(bring_list) => update.mutate({ bring_list })}
        />
      )}
    </div>
  );
}

/** Name of the Bring! list (T43 sends the shopping there): saved when leaving the field or with Enter. */
function BringListField({ saved, onSave }: { saved: string | null; onSave: (name: string | null) => void }) {
  const { t } = useTranslation('settings');
  const [value, setValue] = useState(saved ?? '');
  const save = () => {
    const name = value.trim() || null;
    if (name !== saved) onSave(name);
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    save();
  };
  return (
    <form onSubmit={submit}>
      <Input
        label={t('bring.label')}
        hint={t('bring.hint')}
        value={value}
        onChange={(event) => setValue(event.target.value)}
        onBlur={save}
        autoComplete="off"
        enterKeyHint="done"
      />
    </form>
  );
}
