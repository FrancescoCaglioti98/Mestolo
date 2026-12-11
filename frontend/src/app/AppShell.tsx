import { CookingPot, Settings } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link, NavLink, Outlet } from 'react-router-dom';

import { Button } from '../components/ui';
import { SettingsMenu } from '../features/settings/SettingsMenu';
import { cn } from '../lib/cn';
import { NAV_SECTIONS, type NavSection } from './navigation';

function Brand() {
  const { t } = useTranslation('common');
  return (
    <Link to="/" className="inline-flex min-h-touch items-center gap-2 rounded-xl font-bold tracking-tight">
      <span aria-hidden className="flex size-9 items-center justify-center rounded-xl bg-primary text-primary-foreground">
        <CookingPot className="size-5" />
      </span>
      <span className="text-lg">{t('appName')}</span>
    </Link>
  );
}

/** Sidebar link (computer): icon + label in a row. */
function RowLink({ section }: { section: NavSection }) {
  const { t } = useTranslation('common');
  const Icon = section.icon;
  return (
    <NavLink
      to={section.path}
      end={section.path === '/'}
      className={({ isActive }) =>
        cn(
          'flex min-h-touch items-center gap-3 rounded-xl px-3 text-sm font-medium transition-colors',
          isActive ? 'bg-accent text-accent-foreground' : 'text-muted-foreground hover:bg-muted hover:text-foreground',
        )
      }
    >
      <Icon aria-hidden className="size-5 shrink-0" />
      {t(`nav.${section.id}`)}
    </NavLink>
  );
}

function Sidebar() {
  const { t } = useTranslation(['common', 'settings']);
  return (
    <aside className="sticky top-0 hidden h-dvh w-64 shrink-0 flex-col gap-6 border-r border-border bg-surface px-4 py-5 md:flex">
      <div className="px-1">
        <Brand />
      </div>
      <nav aria-label={t('common:shell.mainNav')} className="flex-1">
        <ul className="flex flex-col gap-1">
          {NAV_SECTIONS.map((section) => (
            <li key={section.id}>
              <RowLink section={section} />
            </li>
          ))}
        </ul>
      </nav>
      <div className="border-t border-border pt-4">
        <SettingsMenu
          trigger={
            <Button variant="ghost" className="w-full justify-start gap-3 px-3 text-muted-foreground hover:text-foreground">
              <Settings aria-hidden />
              {t('settings:menu.open')}
            </Button>
          }
        />
      </div>
    </aside>
  );
}

function MobileHeader() {
  const { t } = useTranslation('settings');
  return (
    <header className="sticky top-0 z-30 flex items-center justify-between gap-2 border-b border-border/60 bg-background/90 px-4 pt-[env(safe-area-inset-top)] backdrop-blur md:hidden">
      <Brand />
      <SettingsMenu
        trigger={
          <Button variant="ghost" size="icon" aria-label={t('menu.open')}>
            <Settings aria-hidden />
          </Button>
        }
      />
    </header>
  );
}

function BottomNav() {
  const { t } = useTranslation('common');
  return (
    <nav
      aria-label={t('shell.mainNav')}
      className="fixed inset-x-0 bottom-0 z-30 border-t border-border bg-surface/95 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden"
    >
      <ul className="mx-auto grid h-bottom-nav max-w-lg grid-cols-5">
        {NAV_SECTIONS.map((section) => {
          const Icon = section.icon;
          return (
            <li key={section.id} className="flex">
              <NavLink
                to={section.path}
                end={section.path === '/'}
                className={({ isActive }) =>
                  cn(
                    'flex min-h-touch flex-1 flex-col items-center justify-center gap-1 text-xs font-medium transition-colors',
                    isActive ? 'text-primary' : 'text-muted-foreground hover:text-foreground',
                  )
                }
              >
                {({ isActive }) => (
                  <>
                    <span
                      className={cn(
                        'flex h-8 w-14 items-center justify-center rounded-full transition-colors',
                        isActive && 'bg-accent',
                      )}
                    >
                      <Icon aria-hidden className="size-5" />
                    </span>
                    {t(`nav.${section.id}`)}
                  </>
                )}
              </NavLink>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}

/**
 * App shell (PIANO.md §5.1): on phones a header (name + settings menu) and the bottom
 * bar with the five sections; on computers (≥ md) a sidebar with the five sections and
 * the settings menu at the bottom. Feature pages render in the `<Outlet>`.
 */
export function AppShell() {
  const { t } = useTranslation('common');
  return (
    <div className="min-h-dvh md:flex">
      <a
        href="#main"
        className="sr-only z-50 rounded-xl bg-primary px-4 py-3 text-primary-foreground focus:not-sr-only focus:fixed focus:left-4 focus:top-4"
      >
        {t('shell.skipToContent')}
      </a>
      <Sidebar />
      <div className="min-w-0 flex-1">
        <MobileHeader />
        <main
          id="main"
          tabIndex={-1}
          className="mx-auto w-full max-w-5xl px-4 pb-[calc(4.25rem_+_env(safe-area-inset-bottom)_+_1.5rem)] pt-5 outline-none md:px-8 md:pb-12 md:pt-10"
        >
          <Outlet />
        </main>
      </div>
      <BottomNav />
    </div>
  );
}
