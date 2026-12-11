import { screen } from '@testing-library/react';
import { useState } from 'react';
import { describe, expect, it, vi } from 'vitest';

import { renderUi } from '../../test/render';
import { Switch } from './Switch';

function Controlled({ onChange }: { onChange?: (checked: boolean) => void }) {
  const [checked, setChecked] = useState(false);
  return (
    <Switch
      label="Opzione"
      description="Spiegazione"
      checked={checked}
      onCheckedChange={(next) => {
        setChecked(next);
        onChange?.(next);
      }}
    />
  );
}

describe('Switch', () => {
  it('is a switch named by its label and described by its description', () => {
    renderUi(<Controlled />);
    const control = screen.getByRole('switch', { name: 'Opzione' });
    expect(control).toHaveAttribute('aria-checked', 'false');
    expect(control).toHaveAccessibleDescription('Spiegazione');
  });

  it('toggles with a click and with the keyboard', async () => {
    const onChange = vi.fn();
    const { user } = renderUi(<Controlled onChange={onChange} />);
    const control = screen.getByRole('switch', { name: 'Opzione' });
    await user.click(control);
    expect(control).toHaveAttribute('aria-checked', 'true');
    control.focus();
    await user.keyboard(' ');
    expect(control).toHaveAttribute('aria-checked', 'false');
    expect(onChange.mock.calls).toEqual([[true], [false]]);
  });

  it('does nothing when disabled', async () => {
    const onChange = vi.fn();
    const { user } = renderUi(
      <Switch label="Opzione" checked={false} disabled onCheckedChange={onChange} />,
    );
    await user.click(screen.getByRole('switch', { name: 'Opzione' }));
    expect(onChange).not.toHaveBeenCalled();
  });
});
