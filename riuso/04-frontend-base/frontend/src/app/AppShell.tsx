import { CookingPot, Menu } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, NavLink, Outlet } from 'react-router-dom';

import { Button, Sheet } from '../components/ui';
import { cn } from '../lib/cn';
import { PRIMARY_SECTIONS, SECONDARY_SECTIONS, type NavSection } from './navigation';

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

/** Sidebar link (desktop) and menu link (phone): icon + label in a row. */
function RowLink({ section, onNavigate }: { section: NavSection; onNavigate?: () => void }) {
  const { t } = useTranslation('common');
  const Icon = section.icon;
  return (
    <NavLink
      to={section.path}
      end={section.path === '/'}
      onClick={onNavigate}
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
  const { t } = useTranslation('common');
  return (
    <aside className="sticky top-0 hidden h-dvh w-64 shrink-0 flex-col gap-6 border-r border-border bg-surface px-4 py-5 md:flex">
      <div className="px-1">
        <Brand />
      </div>
      <nav aria-label={t('shell.mainNav')} className="flex flex-1 flex-col justify-between gap-6">
        <ul className="flex flex-col gap-1">
          {PRIMARY_SECTIONS.map((section) => (
            <li key={section.id}>
              <RowLink section={section} />
            </li>
          ))}
        </ul>
        <ul className="flex flex-col gap-1 border-t border-border pt-4">
          {SECONDARY_SECTIONS.map((section) => (
            <li key={section.id}>
              <RowLink section={section} />
            </li>
          ))}
        </ul>
      </nav>
    </aside>
  );
}

function MobileHeader() {
  const { t } = useTranslation('common');
  const [menuOpen, setMenuOpen] = useState(false);
  return (
    <header className="sticky top-0 z-30 flex items-center justify-between gap-2 border-b border-border/60 bg-background/90 px-4 pt-[env(safe-area-inset-top)] backdrop-blur md:hidden">
      <Brand />
      <Sheet
        open={menuOpen}
        onOpenChange={setMenuOpen}
        title={t('shell.menuTitle')}
        trigger={
          <Button variant="ghost" size="icon" aria-label={t('shell.openMenu')}>
            <Menu aria-hidden />
          </Button>
        }
      >
        <nav aria-label={t('shell.moreNav')}>
          <ul className="flex flex-col gap-1">
            {SECONDARY_SECTIONS.map((section) => (
              <li key={section.id}>
                <RowLink section={section} onNavigate={() => setMenuOpen(false)} />
              </li>
            ))}
          </ul>
        </nav>
      </Sheet>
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
        {PRIMARY_SECTIONS.map((section) => {
          const Icon = section.icon;
          return (
            <li key={section.id} className="flex">
              <NavLink
                to={section.path}
                end={section.path === '/'}
                className={({ isActive }) =>
                  cn(
                    'flex flex-1 flex-col items-center justify-center gap-1 text-xs font-medium transition-colors',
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
 * App shell (PIANO §5): bottom navigation + header with the menu on phones,
 * sidebar on desktop (≥ md). Feature pages render in the `<Outlet>`.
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
