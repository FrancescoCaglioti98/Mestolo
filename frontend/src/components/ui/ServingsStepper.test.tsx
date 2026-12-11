import { screen } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, describe, expect, it } from 'vitest';

import i18n from '../../lib/i18n';
import { MAX_SERVINGS } from '../../lib/limits';
import { renderUi } from '../../test/render';
import { ServingsStepper } from './ServingsStepper';

function Stateful({ initial, min, max }: { initial: number; min?: number; max?: number }) {
  const [value, setValue] = useState(initial);
  return <ServingsStepper value={value} onChange={setValue} min={min} max={max} />;
}

afterEach(async () => {
  await i18n.changeLanguage('it');
});

describe('ServingsStepper', () => {
  it('increments and decrements with translated, pluralised text', async () => {
    const { user } = renderUi(<Stateful initial={2} />);
    expect(screen.getByRole('group', { name: 'Porzioni' })).toBeInTheDocument();
    expect(screen.getByText('2 porzioni')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Una porzione in più' }));
    expect(screen.getByText('3 porzioni')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Una porzione in meno' }));
    await user.click(screen.getByRole('button', { name: 'Una porzione in meno' }));
    expect(screen.getByText('1 porzione')).toBeInTheDocument();
  });

  it('stops at min and max', async () => {
    const { user } = renderUi(<Stateful initial={2} min={1} max={3} />);
    const less = screen.getByRole('button', { name: 'Una porzione in meno' });
    const more = screen.getByRole('button', { name: 'Una porzione in più' });

    await user.click(more);
    expect(screen.getByText('3 porzioni')).toBeInTheDocument();
    expect(more).toBeDisabled();

    await user.click(less);
    await user.click(less);
    expect(screen.getByText('1 porzione')).toBeInTheDocument();
    expect(less).toBeDisabled();
  });

  it('stops at the maximum of the API by default', async () => {
    const { user } = renderUi(<Stateful initial={MAX_SERVINGS - 1} />);
    const more = screen.getByRole('button', { name: 'Una porzione in più' });
    await user.click(more);
    expect(screen.getByText(`${MAX_SERVINGS} porzioni`)).toBeInTheDocument();
    expect(more).toBeDisabled();
  });

  it('announces the value politely', () => {
    renderUi(<Stateful initial={4} />);
    expect(screen.getByText('4 porzioni')).toHaveAttribute('aria-live', 'polite');
  });

  it('speaks English too', async () => {
    await i18n.changeLanguage('en');
    renderUi(<Stateful initial={1} />);
    expect(screen.getByText('1 serving')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'One serving more' })).toBeInTheDocument();
  });
});
