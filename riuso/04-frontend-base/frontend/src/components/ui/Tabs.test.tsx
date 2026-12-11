import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { renderUi } from '../../test/render';
import { Tabs, TabsContent, TabsList, TabsTrigger } from './Tabs';

function Example() {
  return (
    <Tabs defaultValue="ingredients">
      <TabsList>
        <TabsTrigger value="ingredients">Ingredienti</TabsTrigger>
        <TabsTrigger value="steps">Procedimento</TabsTrigger>
      </TabsList>
      <TabsContent value="ingredients">Farina e uova</TabsContent>
      <TabsContent value="steps">Impastate</TabsContent>
    </Tabs>
  );
}

describe('Tabs', () => {
  it('shows the selected panel and switches on click', async () => {
    const { user } = renderUi(<Example />);
    expect(screen.getByRole('tab', { name: 'Ingredienti' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tabpanel')).toHaveTextContent('Farina e uova');

    await user.click(screen.getByRole('tab', { name: 'Procedimento' }));
    expect(screen.getByRole('tab', { name: 'Procedimento' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tabpanel')).toHaveTextContent('Impastate');
  });

  it('moves between tabs with the arrow keys', async () => {
    const { user } = renderUi(<Example />);
    await user.click(screen.getByRole('tab', { name: 'Ingredienti' }));
    await user.keyboard('{ArrowRight}');
    expect(screen.getByRole('tab', { name: 'Procedimento' })).toHaveFocus();
    expect(screen.getByRole('tabpanel')).toHaveTextContent('Impastate');
  });
});
