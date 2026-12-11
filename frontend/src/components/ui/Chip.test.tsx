import { screen } from '@testing-library/react';
import { useState } from 'react';
import { describe, expect, it } from 'vitest';

import { renderUi } from '../../test/render';
import { Chip, ChipButton } from './Chip';

describe('Chip', () => {
  it('shows its text with the tone colours', () => {
    renderUi(
      <>
        <Chip tone="danger">Finito</Chip>
        <Chip>Primo</Chip>
      </>,
    );
    expect(screen.getByText('Finito').parentElement).toHaveClass('bg-danger-soft', 'text-danger');
    expect(screen.getByText('Primo').parentElement).toHaveClass('bg-muted');
  });
});

describe('ChipButton', () => {
  function Toggle() {
    const [selected, setSelected] = useState(false);
    return (
      <ChipButton selected={selected} onClick={() => setSelected((s) => !s)}>
        Veloci
      </ChipButton>
    );
  }

  it('toggles aria-pressed and has a 44 px touch target', async () => {
    const { user } = renderUi(<Toggle />);
    const chip = screen.getByRole('button', { name: 'Veloci' });
    expect(chip).toHaveAttribute('aria-pressed', 'false');
    expect(chip).toHaveClass('min-h-touch');
    await user.click(chip);
    expect(chip).toHaveAttribute('aria-pressed', 'true');
    await user.click(chip);
    expect(chip).toHaveAttribute('aria-pressed', 'false');
  });
});
