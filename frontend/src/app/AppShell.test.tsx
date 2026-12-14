import { screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import i18n from '../lib/i18n';
import { renderApp } from '../test/render';
import { NAV_SECTIONS } from './navigation';

const label = (id: string) => i18n.t(`common:nav.${id}`);

/** jsdom ignores CSS: both navigations are in the DOM, told apart by their classes. */
function bottomNav() {
  const name = i18n.t('common:shell.mainNav');
  return screen.getAllByRole('navigation', { name }).find((nav) => nav.classList.contains('fixed'))!;
}

function sidebar() {
  return screen.getByRole('complementary');
}

beforeEach(() => {
  // The settings menu reads /api/settings; the shell tests do not open it.
  vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('no backend in this test'));
});

afterEach(async () => {
  await i18n.changeLanguage('it');
});

describe('AppShell', () => {
  it('has the five sections in the bottom bar and in the sidebar, and nothing else', () => {
    renderApp('/');
    expect(NAV_SECTIONS.map((s) => s.id)).toEqual(['today', 'plan', 'recipes', 'shopping', 'pantry']);

    const bottom = within(bottomNav()).getAllByRole('link');
    expect(bottom.map((link) => link.textContent)).toEqual(['Oggi', 'Piano', 'Ricette', 'Spesa', 'Dispensa']);
    expect(bottomNav()).toHaveClass('md:hidden');

    const side = within(sidebar().querySelector('nav')!).getAllByRole('link');
    expect(side.map((link) => link.textContent)).toEqual(NAV_SECTIONS.map((s) => label(s.id)));
    expect(sidebar()).toHaveClass('hidden', 'md:flex');
  });

  it('has the settings as a menu of the bar, not as a section', () => {
    renderApp('/');
    // Phone: an icon button in the header; computer: a row at the bottom of the sidebar.
    const buttons = screen.getAllByRole('button', { name: 'Impostazioni' });
    expect(buttons).toHaveLength(2);
    expect(within(sidebar()).getByRole('button', { name: 'Impostazioni' })).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Impostazioni' })).not.toBeInTheDocument();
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

  it('shows a placeholder with an h1 for every section still to build, without buttons', () => {
    // Built sections: Ricette (T11), Piano (T21), Spesa (T41), Dispensa (T31).
    for (const section of NAV_SECTIONS.filter((s) => !['recipes', 'plan', 'shopping', 'pantry'].includes(s.id))) {
      const { unmount } = renderApp(section.path);
      const main = within(screen.getByRole('main'));
      expect(main.getByRole('heading', { level: 1, name: label(section.id) })).toBeInTheDocument();
      expect(main.getByRole('heading', { level: 2, name: 'In arrivo' })).toBeInTheDocument();
      expect(main.queryAllByRole('button')).toEqual([]);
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
    expect(screen.getAllByRole('button', { name: 'Settings' })).toHaveLength(2);
    expect(document.documentElement.lang).toBe('en');
  });
});
