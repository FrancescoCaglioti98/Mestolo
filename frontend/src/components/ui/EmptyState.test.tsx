import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { renderUi } from '../../test/render';
import { Button } from './Button';
import { EmptyState } from './EmptyState';
import { PageHeader } from './PageHeader';
import { Skeleton } from './Skeleton';

describe('EmptyState', () => {
  it('explains the empty list and offers the next steps', () => {
    renderUi(
      <EmptyState
        title="Il ricettario è vuoto"
        description="Importa una ricetta"
        actions={<Button>Importa da link</Button>}
      />,
    );
    expect(screen.getByRole('heading', { level: 2, name: 'Il ricettario è vuoto' })).toBeInTheDocument();
    expect(screen.getByText('Importa una ricetta')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Importa da link' })).toBeInTheDocument();
  });

  it('can be the page heading', () => {
    renderUi(<EmptyState titleAs="h1" title="Pagina non trovata" />);
    expect(screen.getByRole('heading', { level: 1, name: 'Pagina non trovata' })).toBeInTheDocument();
  });
});

describe('PageHeader', () => {
  it('renders the page h1 with description and actions', () => {
    renderUi(<PageHeader title="Ricette" description="Il tuo ricettario" actions={<Button>Nuova</Button>} />);
    expect(screen.getByRole('heading', { level: 1, name: 'Ricette' })).toBeInTheDocument();
    expect(screen.getByText('Il tuo ricettario')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Nuova' })).toBeInTheDocument();
  });
});

describe('Skeleton', () => {
  it('is hidden from screen readers and sized by className', () => {
    const { container } = renderUi(<Skeleton className="h-5 w-1/2" />);
    const block = container.querySelector('[data-skeleton]');
    expect(block).toHaveAttribute('aria-hidden', 'true');
    expect(block).toHaveClass('h-5', 'w-1/2', 'bg-muted');
  });
});
