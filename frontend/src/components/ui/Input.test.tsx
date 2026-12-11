import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { renderUi } from '../../test/render';
import { Input } from './Input';

describe('Input', () => {
  it('is labelled and described by its hint', async () => {
    const { user } = renderUi(<Input label="Nome della ricetta" hint="Il nome nel ricettario." />);
    const input = screen.getByLabelText('Nome della ricetta');
    expect(input).toHaveAccessibleDescription('Il nome nel ricettario.');
    expect(input).not.toHaveAttribute('aria-invalid');
    await user.type(input, 'Lasagne');
    expect(input).toHaveValue('Lasagne');
  });

  it('marks an error as invalid and announces it instead of the hint', () => {
    renderUi(<Input label="Porzioni" hint="Quante persone" error="Inserisci un numero maggiore di zero." />);
    const input = screen.getByLabelText('Porzioni');
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(input).toHaveAccessibleDescription('Inserisci un numero maggiore di zero.');
    expect(screen.queryByText('Quante persone')).not.toBeInTheDocument();
  });

  it('can hide the label visually but keep it for screen readers', () => {
    renderUi(<Input label="Cerca" hideLabel />);
    expect(screen.getByLabelText('Cerca')).toBeInTheDocument();
    expect(screen.getByText('Cerca')).toHaveClass('sr-only');
  });

  it('keeps an explicit id', () => {
    renderUi(<Input label="Nome" id="recipe-name" />);
    expect(screen.getByLabelText('Nome')).toHaveAttribute('id', 'recipe-name');
  });
});
