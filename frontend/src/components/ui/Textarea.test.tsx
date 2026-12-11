import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { renderUi } from '../../test/render';
import { Textarea } from './Textarea';

describe('Textarea', () => {
  it('is labelled, described and keeps the pasted lines', async () => {
    const { user } = renderUi(<Textarea label="Ingredienti" hint="Una riga per ingrediente." error={undefined} />);
    const field = screen.getByLabelText('Ingredienti');
    expect(field).toHaveAccessibleDescription('Una riga per ingrediente.');
    await user.type(field, '2 uova{Enter}sale q.b.');
    expect(field).toHaveValue('2 uova\nsale q.b.');
  });

  it('announces an error instead of the hint', () => {
    renderUi(<Textarea label="Note" hint="Facoltative" error="Troppo lungo." />);
    expect(screen.getByLabelText('Note')).toHaveAttribute('aria-invalid', 'true');
    expect(screen.getByLabelText('Note')).toHaveAccessibleDescription('Troppo lungo.');
  });
});
