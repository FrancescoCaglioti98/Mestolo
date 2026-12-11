import type { TFunction } from 'i18next';
import { CopyCheck, Link2, RotateCcw, TriangleAlert } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';

import { Button, Card, Input, PageHeader } from '../../components/ui';
import { EMPTY_FORM } from '../recipes/form';
import { BackToRecipes } from '../recipes/RecipeDetailPage';
import { RecipeForm } from '../recipes/RecipeEditorPage';
import { formOfDraft, importProblem, sourceHost, useImportRecipe } from './api';
import type { ImportDraft, ImportProblem } from './types';

/** Longest address the server accepts as `source_url` (docs/API.md). */
const MAX_URL = 2000;

/** Why the import failed, from the codes of the server (translated here). */
function failureDetail(t: TFunction<'recipeImport'>, problem: ImportProblem & { kind: 'import_failed' }) {
  if (problem.reason === 'http_status' && problem.status !== null) {
    return t('failed.http_status', { status: problem.status });
  }
  return t(`failed.${problem.reason}`);
}

function UrlForm({
  onDraft,
  onFailed,
}: {
  onDraft: (draft: ImportDraft) => void;
  onFailed: (problem: ImportProblem & { kind: 'import_failed' }) => void;
}) {
  const { t } = useTranslation('recipeImport');
  const [url, setUrl] = useState('');
  const importRecipe = useImportRecipe();
  const problem = importRecipe.isError ? importProblem(importRecipe.error) : null;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (importRecipe.isPending) return;
    importRecipe.mutate(url, {
      onSuccess: onDraft,
      onError: (error) => {
        const found = importProblem(error);
        if (found.kind === 'import_failed') onFailed(found);
      },
    });
  };

  return (
    <Card className="p-5">
      <form onSubmit={submit} noValidate className="flex flex-col gap-4">
        <Input
          label={t('url.label')}
          placeholder={t('url.placeholder')}
          type="url"
          inputMode="url"
          autoComplete="off"
          autoCapitalize="off"
          spellCheck={false}
          enterKeyHint="go"
          value={url}
          onChange={(event) => setUrl(event.target.value)}
          error={problem?.kind === 'invalid_url' ? t(`invalidUrl.${problem.problem}`) : undefined}
          maxLength={MAX_URL}
        />
        <div className="flex flex-wrap items-center gap-3">
          <Button type="submit" loading={importRecipe.isPending}>
            <Link2 aria-hidden />
            {importRecipe.isPending ? t('url.reading') : t('url.submit')}
          </Button>
          <Button asChild variant="ghost">
            <Link to="/recipes/new">{t('url.write')}</Link>
          </Button>
        </div>
      </form>
    </Card>
  );
}

function RestartButton({ onRestart }: { onRestart: () => void }) {
  const { t } = useTranslation('recipeImport');
  return (
    <Button variant="secondary" className="self-start" onClick={onRestart}>
      <RotateCcw aria-hidden />
      {t('restart')}
    </Button>
  );
}

function DraftNotice({ draft, onRestart }: { draft: ImportDraft; onRestart: () => void }) {
  const { t } = useTranslation('recipeImport');
  return (
    <div className="mb-6 flex flex-col gap-3">
      <div role="status" className="flex flex-col gap-1 rounded-2xl bg-info-soft p-4 text-sm">
        <p className="font-medium">{t('draft.title', { host: sourceHost(draft.source_url) })}</p>
        <p>{t('draft.description')}</p>
      </div>
      {draft.duplicates.length > 0 && (
        <div role="alert" className="flex flex-col gap-2 rounded-2xl bg-warning-soft p-4 text-sm">
          <p className="inline-flex items-center gap-2 font-medium [&_svg]:size-4">
            <CopyCheck aria-hidden />
            {t('duplicates.title', { count: draft.duplicates.length })}
          </p>
          <ul className="flex flex-col gap-1">
            {draft.duplicates.map((duplicate) => (
              <li key={duplicate.id}>
                <Link to={`/recipes/${duplicate.id}`} className="font-medium underline">
                  {duplicate.title}
                </Link>
              </li>
            ))}
          </ul>
          <p>{t('duplicates.saveAnyway')}</p>
        </div>
      )}
      <RestartButton onRestart={onRestart} />
    </div>
  );
}

function FailedNotice({
  problem,
  onRestart,
}: {
  problem: ImportProblem & { kind: 'import_failed' };
  onRestart: () => void;
}) {
  const { t } = useTranslation('recipeImport');
  return (
    <div className="mb-6 flex flex-col gap-3">
      <div role="alert" className="flex flex-col gap-1 rounded-2xl bg-danger-soft p-4 text-sm">
        <p className="inline-flex items-center gap-2 font-medium text-danger [&_svg]:size-4">
          <TriangleAlert aria-hidden />
          {t('failed.title')}
        </p>
        <p>{failureDetail(t, problem)}</p>
        <p>{t('failed.writeBelow')}</p>
      </div>
      <RestartButton onRestart={onRestart} />
    </div>
  );
}

type Stage =
  | { kind: 'url' }
  | { kind: 'draft'; draft: ImportDraft }
  | { kind: 'failed'; problem: ImportProblem & { kind: 'import_failed' } };

/**
 * `/recipes/import`: import a recipe from a link (PIANO.md §4.2, T12). The page read by
 * the server becomes a draft shown in the recipe editor (editable preview, with the
 * live recognition of the lines); nothing is saved until "Salva". If the page cannot
 * be read the same editor opens empty, with the reason: never a dead end.
 */
export function ImportRecipePage() {
  const { t } = useTranslation('recipeImport');
  const [stage, setStage] = useState<Stage>({ kind: 'url' });
  // A new key for every result: the editor starts again from its values.
  const [round, setRound] = useState(0);
  const show = (next: Stage) => {
    setStage(next);
    setRound((value) => value + 1);
    window.scrollTo?.(0, 0);
  };
  const restart = () => show({ kind: 'url' });

  return (
    <div className="flex flex-col">
      <BackToRecipes />
      <PageHeader title={t('title')} description={stage.kind === 'url' ? t('description') : undefined} />
      {stage.kind === 'url' && (
        <UrlForm
          onDraft={(draft) => show({ kind: 'draft', draft })}
          onFailed={(problem) => show({ kind: 'failed', problem })}
        />
      )}
      {stage.kind === 'draft' && (
        <>
          <DraftNotice draft={stage.draft} onRestart={restart} />
          <RecipeForm
            key={round}
            initial={formOfDraft(stage.draft)}
            cancelTo="/recipes"
            importedPhoto={
              stage.draft.image_token && stage.draft.image_preview_url
                ? { token: stage.draft.image_token, previewUrl: stage.draft.image_preview_url }
                : undefined
            }
          />
        </>
      )}
      {stage.kind === 'failed' && (
        <>
          <FailedNotice problem={stage.problem} onRestart={restart} />
          <RecipeForm key={round} initial={EMPTY_FORM} cancelTo="/recipes" />
        </>
      )}
    </div>
  );
}

/** "Importa da link": entry point from the recipe book (header and empty state, PIANO.md §5.1). */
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
