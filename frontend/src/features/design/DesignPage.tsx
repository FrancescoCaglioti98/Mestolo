import { BookOpen, CircleCheck, Plus, TriangleAlert } from 'lucide-react';
import { useState, type ReactNode } from 'react';
import { useTranslation } from 'react-i18next';

import {
  Button,
  Card,
  CardBody,
  CardDescription,
  CardMedia,
  CardTitle,
  Chip,
  ChipButton,
  Dialog,
  DialogClose,
  EmptyState,
  Input,
  PageHeader,
  ServingsStepper,
  Sheet,
  SheetClose,
  Skeleton,
  Tabs,
  TabsContent,
  TabsList,
  TabsTrigger,
  Textarea,
  useToast,
  type ChipTone,
} from '../../components/ui';

/** Colour tokens (docs/design.md): background + text pairs checked by `src/styles/tokens.test.ts`. */
const SWATCHES = [
  { name: 'background', className: 'bg-background text-foreground' },
  { name: 'surface', className: 'bg-surface text-foreground' },
  { name: 'muted', className: 'bg-muted text-muted-foreground' },
  { name: 'primary', className: 'bg-primary text-primary-foreground' },
  { name: 'accent', className: 'bg-accent text-accent-foreground' },
  { name: 'success', className: 'bg-success-soft text-success' },
  { name: 'warning', className: 'bg-warning-soft text-warning' },
  { name: 'danger', className: 'bg-danger-soft text-danger' },
  { name: 'danger-solid', className: 'bg-danger-solid text-danger-solid-foreground' },
  { name: 'info', className: 'bg-info-soft text-info' },
] as const;

const CHIP_TONES: readonly ChipTone[] = ['neutral', 'accent', 'success', 'warning', 'danger', 'info'];

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-xl font-semibold">{title}</h2>
      {children}
    </section>
  );
}

function Row({ children }: { children: ReactNode }) {
  return <div className="flex flex-wrap items-center gap-2">{children}</div>;
}

/**
 * `/design`: every component of `src/components/ui/` with its variants, in the current
 * theme (light/dark follow the system). Reference for the tasks that build the screens.
 */
export function DesignPage() {
  const { t } = useTranslation(['design', 'common']);
  const { toast } = useToast();
  const [filter, setFilter] = useState(true);
  const [servings, setServings] = useState(4);

  return (
    <>
      <PageHeader title={t('design:title')} description={t('design:description')} />
      <div className="flex flex-col gap-8">
        <Section title={t('design:colors.title')}>
          <ul className="grid grid-cols-2 gap-2 sm:grid-cols-5">
            {SWATCHES.map((swatch) => (
              <li
                key={swatch.name}
                className={`flex min-h-16 flex-col justify-between rounded-xl border border-border p-2 ${swatch.className}`}
              >
                <span className="text-lg font-semibold">{t('design:colors.sample')}</span>
                <code className="text-xs">{swatch.name}</code>
              </li>
            ))}
          </ul>
        </Section>

        <Section title={t('design:buttons.title')}>
          <Row>
            <Button>{t('design:buttons.primary')}</Button>
            <Button variant="secondary">{t('design:buttons.secondary')}</Button>
            <Button variant="ghost">{t('design:buttons.ghost')}</Button>
            <Button variant="danger">{t('design:buttons.danger')}</Button>
            <Button loading>{t('design:buttons.loading')}</Button>
            <Button size="icon" variant="secondary" aria-label={t('design:buttons.icon')}>
              <Plus aria-hidden />
            </Button>
          </Row>
        </Section>

        <Section title={t('design:chips.title')}>
          <Row>
            {CHIP_TONES.map((tone) => (
              <Chip key={tone} tone={tone}>
                {t(`design:chips.${tone}`)}
              </Chip>
            ))}
            <Chip tone="success" icon={<CircleCheck aria-hidden />}>
              {t('design:chips.success')}
            </Chip>
            <Chip tone="warning" icon={<TriangleAlert aria-hidden />}>
              {t('design:chips.warning')}
            </Chip>
          </Row>
          <Row>
            <ChipButton selected={filter} onClick={() => setFilter((value) => !value)}>
              {t('design:chips.filter')}
            </ChipButton>
            <ChipButton>{t('design:chips.accent')}</ChipButton>
          </Row>
        </Section>

        <Section title={t('design:card.title')}>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <Card>
              <CardMedia />
              <CardBody>
                <CardTitle>{t('design:card.recipe')}</CardTitle>
                <CardDescription>{t('design:card.meta')}</CardDescription>
              </CardBody>
            </Card>
          </div>
        </Section>

        <Section title={t('design:input.title')}>
          <div className="grid max-w-md gap-4">
            <Input label={t('design:input.label')} hint={t('design:input.hint')} />
            <Input label={t('design:input.errorLabel')} error={t('design:input.error')} inputMode="numeric" />
            <Textarea label={t('design:input.textareaLabel')} hint={t('design:input.textareaHint')} rows={3} />
          </div>
        </Section>

        <Section title={t('design:tabs.title')}>
          <Tabs defaultValue="ingredients">
            <TabsList>
              <TabsTrigger value="ingredients">{t('design:tabs.ingredients')}</TabsTrigger>
              <TabsTrigger value="steps">{t('design:tabs.steps')}</TabsTrigger>
            </TabsList>
            <TabsContent value="ingredients">{t('design:tabs.ingredientsText')}</TabsContent>
            <TabsContent value="steps">{t('design:tabs.stepsText')}</TabsContent>
          </Tabs>
        </Section>

        <Section title={t('design:stepper.title')}>
          <Row>
            <ServingsStepper value={servings} onChange={setServings} />
          </Row>
        </Section>

        <Section title={t('design:overlays.title')}>
          <Row>
            <Sheet
              trigger={<Button variant="secondary">{t('design:overlays.openSheet')}</Button>}
              title={t('design:overlays.sheetTitle')}
              description={t('design:overlays.sheetDescription')}
              footer={
                <SheetClose asChild>
                  <Button>{t('design:overlays.confirm')}</Button>
                </SheetClose>
              }
            >
              <p>{t('design:overlays.sheetBody')}</p>
            </Sheet>
            <Dialog
              trigger={<Button variant="secondary">{t('design:overlays.openDialog')}</Button>}
              title={t('design:overlays.dialogTitle')}
              description={t('design:overlays.dialogDescription')}
              footer={
                <>
                  <DialogClose asChild>
                    <Button variant="secondary">{t('common:actions.cancel')}</Button>
                  </DialogClose>
                  <DialogClose asChild>
                    <Button variant="danger">{t('design:buttons.danger')}</Button>
                  </DialogClose>
                </>
              }
            />
            <Button
              variant="secondary"
              onClick={() =>
                toast({
                  title: t('design:overlays.toastTitle'),
                  tone: 'success',
                  action: {
                    label: t('common:actions.undo'),
                    onClick: () => toast({ title: t('design:overlays.toastUndone') }),
                  },
                })
              }
            >
              {t('design:overlays.showToast')}
            </Button>
          </Row>
        </Section>

        <Section title={t('design:empty.title')}>
          <EmptyState
            icon={<BookOpen aria-hidden />}
            title={t('design:empty.emptyTitle')}
            description={t('design:empty.emptyDescription')}
          />
          <div aria-busy="true" className="flex flex-col gap-2">
            <span className="sr-only">{t('common:loading')}</span>
            <Skeleton className="h-5 w-2/3" />
            <Skeleton className="h-5 w-1/2" />
            <Skeleton className="h-24 w-full" />
          </div>
        </Section>
      </div>
    </>
  );
}
