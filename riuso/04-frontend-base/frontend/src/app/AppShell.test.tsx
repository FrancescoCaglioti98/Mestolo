import { screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';

import i18n from '../lib/i18n';
import { renderApp } from '../test/render';
import { NAV_SECTIONS, PRIMARY_SECTIONS, SECONDARY_SECTIONS } from './navigation';

const label = (id: string) => i18n.t(`common:nav.${id}`);

/** jsdom ignores CSS: both navigations are in the DOM, told apart by their classes. */
function bottomNav() {
  const name = i18n.t('common:shell.mainNav');
  return screen.getAllByRole('navigation', { name }).find((nav) => nav.classList.contains('fixed'))!;
}

function sidebarNav() {
  return screen.getByRole('complementary').querySelector('nav')!;
}

afterEach(async () => {
  await i18n.changeLanguage('it');
});

describe('AppShell', () => {
  it('has the five main sections in the bottom bar and all seven in the sidebar', () => {
    renderApp('/');
    expect(PRIMARY_SECTIONS.map((s) => s.id)).toEqual(['today', 'plan', 'recipes', 'shopping', 'pantry']);
    expect(SECONDARY_SECTIONS.map((s) => s.id)).toEqual(['people', 'settings']);

    const bottom = within(bottomNav()).getAllByRole('link');
    expect(bottom.map((link) => link.textContent)).toEqual(['Oggi', 'Piano', 'Ricette', 'Spesa', 'Dispensa']);
    expect(bottomNav()).toHaveClass('md:hidden');

    const side = within(sidebarNav()).getAllByRole('link');
    expect(side.map((link) => link.textContent)).toEqual(NAV_SECTIONS.map((s) => label(s.id)));
    expect(screen.getByRole('complementary')).toHaveClass('hidden', 'md:flex');
  });

  it('marks the current section and navigates on click', async () => {
    const { user, router } = renderApp('/');
    const nav = within(bottomNav());
    expect(nav.getByRole('link', { name: 'Oggi' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('heading', { level: 1, name: 'Oggi' })).toBeInTheDocument();

    await user.click(nav.getByRole('link', { name: 'Ricette' }));
    expect(router.state.location.pathname).toBe('/recipes');
    expect(screen.getByRole('heading', { level: 1, name: 'Ricette' })).toBeInTheDocument();
    expect(nav.getByRole('link', { name: 'Ricette' })).toHaveAttribute('aria-current', 'page');
    // "Oggi" is `/`: it must not stay active on the other sections.
    expect(nav.getByRole('link', { name: 'Oggi' })).not.toHaveAttribute('aria-current');
  });

  it('opens People and Settings from the phone menu, which closes after the choice', async () => {
    const { user, router } = renderApp('/');
    await user.click(screen.getByRole('button', { name: 'Apri il menu' }));
    const menu = screen.getByRole('dialog', { name: 'Menu' });
    expect(within(menu).getAllByRole('link').map((l) => l.textContent)).toEqual(['Persone', 'Impostazioni']);

    await user.click(within(menu).getByRole('link', { name: 'Impostazioni' }));
    expect(router.state.location.pathname).toBe('/settings');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 1, name: 'Impostazioni' })).toBeInTheDocument();
  });

  it('shows an h1 for every section, and a placeholder for the sections not built yet', () => {
    // Sections whose task replaced the placeholder page (T08: settings, T12: people, T13: recipes,
    // T21: plan, T24: shopping, T28: pantry).
    const built = new Set<string>(['settings', 'people', 'recipes', 'plan', 'shopping', 'pantry']);
    for (const section of NAV_SECTIONS) {
      const { unmount } = renderApp(section.path);
      expect(screen.getByRole('heading', { level: 1, name: label(section.id) })).toBeInTheDocument();
      const placeholder = screen.queryByRole('heading', { level: 2, name: 'In arrivo' });
      if (built.has(section.id)) expect(placeholder).not.toBeInTheDocument();
      else expect(placeholder).toBeInTheDocument();
      unmount();
    }
  });

  it('keeps the shell around the not-found page', () => {
    renderApp('/does-not-exist');
    expect(screen.getByRole('heading', { level: 1, name: 'Pagina non trovata' })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: "Torna all'inizio" })).toHaveAttribute('href', '/');
    expect(within(bottomNav()).getAllByRole('link')).toHaveLength(5);
  });

  it('has a skip link to the main content', () => {
    renderApp('/');
    expect(screen.getByRole('link', { name: 'Vai al contenuto' })).toHaveAttribute('href', '#main');
    expect(screen.getByRole('main')).toHaveAttribute('id', 'main');
  });

  it('follows the interface language', async () => {
    await i18n.changeLanguage('en');
    renderApp('/');
    expect(within(bottomNav()).getAllByRole('link').map((l) => l.textContent)).toEqual([
      'Today',
      'Plan',
      'Recipes',
      'Shopping',
      'Pantry',
    ]);
    expect(document.documentElement.lang).toBe('en');
  });
});
