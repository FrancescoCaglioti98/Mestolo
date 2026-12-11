import type { TFunction } from 'i18next';
import { ClipboardPaste, CopyCheck, Link2, RotateCcw } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';

import { Button, Card, CardBody, Input, PageHeader } from '../../components/ui';
import { BackToRecipes } from '../recipes/RecipeDetailPage';
import { RecipeForm } from '../recipes/RecipeEditorPage';
import { formOfDraft, importProblem, sourceHost, useImportRecipe } from './api';
import type { ImportDraft, ImportProblem } from './types';

/** The message of a failed import (codes of the server, translated here). */
function problemMessage(t: TFunction<'recipeImport'>, problem: ImportProblem): string {
  if (problem.kind === 'invalid_url') return t(`invalidUrl.${problem.problem}`);
  if (problem.kind === 'import_failed') {
    const detail =
      problem.reason === 'http_status' && problem.status !== null
        ? t('failed.http_status', { status: problem.status })
        : t(`failed.${problem.reason}`);
    return `${t('failed.title')} ${detail}`;
  }
  return t('failed.unexpected');
}

/** The import failed: say why and propose pasting the text by hand (PIANO §4.2.1). */
function ImportFailed({ problem }: { problem: ImportProblem }) {
  const { t } = useTranslation('recipeImport');
  return (
    <div role="alert" className="flex flex-col gap-3 rounded-2xl bg-danger-soft p-4 text-sm">
      <p className="font-medium text-danger">{problemMessage(t, problem)}</p>
      {problem.kind !== 'invalid_url' && (
        <>
          <p>{t('paste.description')}</p>
          <Button asChild variant="secondary" className="self-start">
            <Link to="/recipes/new">
              <ClipboardPaste aria-hidden />
              {t('paste.action')}
            </Link>
          </Button>
        </>
      )}
    </div>
  );
}

function UrlForm({ onDraft }: { onDraft: (draft: ImportDraft) => void }) {
  const { t } = useTranslation('recipeImport');
  const [url, setUrl] = useState('');
  const importRecipe = useImportRecipe();
  const problem = importRecipe.isError ? importProblem(importRecipe.error) : null;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (importRecipe.isPending) return;
    importRecipe.mutate(url, { onSuccess: onDraft });
  };

  return (
    <Card>
      <CardBody className="gap-4 p-5">
        <form onSubmit={submit} noValidate className="flex flex-col gap-4">
          <Input
            label={t('url.label')}
            hint={t('url.hint')}
            placeholder={t('url.placeholder')}
            type="url"
            inputMode="url"
            autoComplete="off"
            autoCapitalize="off"
            spellCheck={false}
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            error={problem?.kind === 'invalid_url' ? problemMessage(t, problem) : undefined}
            maxLength={2000}
          />
          <Button type="submit" size="lg" loading={importRecipe.isPending} className="self-start">
            <Link2 aria-hidden />
            {importRecipe.isPending ? t('url.reading') : t('url.submit')}
          </Button>
        </form>
        {problem && problem.kind !== 'invalid_url' && <ImportFailed problem={problem} />}
        {!problem && (
          <p className="text-sm text-muted-foreground">
            {t('paste.orBefore')}{' '}
            <Link to="/recipes/new" className="font-medium text-foreground underline">
              {t('paste.orLink')}
            </Link>
          </p>
        )}
      </CardBody>
    </Card>
  );
}

function DraftNotice({ draft, onRestart }: { draft: ImportDraft; onRestart: () => void }) {
  const { t } = useTranslation('recipeImport');
  return (
    <div className="mb-6 flex flex-col gap-3">
      <div role="status" className="flex flex-col gap-2 rounded-2xl bg-info-soft p-4 text-sm">
        <p className="font-medium">{t('draft.title', { host: sourceHost(draft.source_url) })}</p>
        <p>{t('draft.description')}</p>
      </div>
      {draft.duplicates.length > 0 && (
        <div role="alert" className="flex flex-col gap-2 rounded-2xl bg-warning-soft p-4 text-sm">
          <p className="inline-flex items-center gap-2 font-medium text-warning [&_svg]:size-4">
            <CopyCheck aria-hidden />
            {t('duplicates.title', { count: draft.duplicates.length })}
          </p>
          <ul className="flex flex-col gap-1">
            {draft.duplicates.map((duplicate) => (
              <li key={duplicate.id}>
                <Link to={`/recipes/${duplicate.id}`} className="font-medium underline">
                  {t('duplicates.open', { title: duplicate.title })}
                </Link>
              </li>
            ))}
          </ul>
          <p>{t('duplicates.saveAnyway')}</p>
        </div>
      )}
      <Button variant="ghost" className="self-start" onClick={onRestart}>
        <RotateCcw aria-hidden />
        {t('draft.restart')}
      </Button>
    </div>
  );
}

/**
 * `/recipes/import`: import a recipe from a link (PIANO §4.2.1, T14). The page read by
 * the server becomes a draft shown in the recipe editor (editable preview, with the
 * live parser and compatibility of the editor); nothing is saved until "Salva".
 */
export function ImportRecipePage() {
  const { t } = useTranslation('recipeImport');
  const [draft, setDraft] = useState<ImportDraft | null>(null);
  // A new key for every draft: the editor starts again from its values.
  const [round, setRound] = useState(0);

  return (
    <>
      <BackToRecipes />
      <PageHeader title={t('title')} description={draft ? undefined : t('description')} />
      {draft === null ? (
        <UrlForm
          onDraft={(next) => {
            setDraft(next);
            setRound((value) => value + 1);
          }}
        />
      ) : (
        <>
          <DraftNotice draft={draft} onRestart={() => setDraft(null)} />
          <RecipeForm
            key={round}
            initial={formOfDraft(draft)}
            source={{ source_type: 'url', source_url: draft.source_url, image_url: draft.image_url }}
            importedImage={
              draft.image_token && draft.image_preview_url
                ? { token: draft.image_token, previewUrl: draft.image_preview_url }
                : undefined
            }
          />
        </>
      )}
    </>
  );
}

/** "Importa da link": entry point from the recipe book (also in its empty state, PIANO §5). */
export function ImportFromLinkButton({ variant = 'secondary' }: { variant?: 'primary' | 'secondary' }) {
  const { t } = useTranslation('recipeImport');
  return (
    <Button asChild variant={variant}>
      <Link to="/recipes/import">
        <Link2 aria-hidden />
        {t('entry')}
      </Link>
    </Button>
  );
}
