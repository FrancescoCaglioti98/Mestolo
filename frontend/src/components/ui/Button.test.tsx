import { screen } from '@testing-library/react';
import { Link } from 'react-router-dom';
import { describe, expect, it, vi } from 'vitest';

import { renderUi } from '../../test/render';
import { Button } from './Button';

describe('Button', () => {
  it('is a non-submitting button that calls onClick', async () => {
    const onClick = vi.fn();
    const { user } = renderUi(<Button onClick={onClick}>Salva</Button>);
    const button = screen.getByRole('button', { name: 'Salva' });
    expect(button).toHaveAttribute('type', 'button');
    await user.click(button);
    expect(onClick).toHaveBeenCalledOnce();
  });

  it('keeps an explicit type (submit in a form)', () => {
    renderUi(<Button type="submit">Invia</Button>);
    expect(screen.getByRole('button', { name: 'Invia' })).toHaveAttribute('type', 'submit');
  });

  it('applies the variant and a 44 px minimum touch target to every size', () => {
    renderUi(
      <>
        <Button variant="danger">Elimina</Button>
        <Button size="lg">Grande</Button>
        <Button size="icon" aria-label="Aggiungi" />
      </>,
    );
    expect(screen.getByRole('button', { name: 'Elimina' })).toHaveClass('bg-danger-solid', 'min-h-touch');
    expect(screen.getByRole('button', { name: 'Grande' }).className).toMatch(/min-h-\[3\.25rem\]/);
    expect(screen.getByRole('button', { name: 'Aggiungi' })).toHaveClass('size-11');
  });

  it('is disabled and busy while loading', async () => {
    const onClick = vi.fn();
    const { user } = renderUi(
      <Button loading onClick={onClick}>
        Salvataggio
      </Button>,
    );
    const button = screen.getByRole('button', { name: 'Salvataggio' });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute('aria-busy', 'true');
    await user.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });

  it('renders a router link with the button styles (asChild)', () => {
    renderUi(
      <Button asChild variant="secondary">
        <Link to="/recipes">Ricette</Link>
      </Button>,
    );
    const link = screen.getByRole('link', { name: 'Ricette' });
    expect(link).toHaveAttribute('href', '/recipes');
    expect(link).toHaveClass('min-h-touch', 'border-border');
    expect(link).not.toHaveAttribute('type');
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });
});
