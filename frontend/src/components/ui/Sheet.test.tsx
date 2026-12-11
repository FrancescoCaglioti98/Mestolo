import { screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { renderUi } from '../../test/render';
import { Button } from './Button';
import { Dialog, DialogClose } from './Dialog';
import { Sheet, SheetClose } from './Sheet';

describe('Sheet', () => {
  function Example() {
    return (
      <Sheet
        trigger={<Button>Apri</Button>}
        title="Aggiungi al piano"
        description="Scegli il giorno"
        footer={
          <SheetClose asChild>
            <Button>Conferma</Button>
          </SheetClose>
        }
      >
        <p>Contenuto</p>
      </Sheet>
    );
  }

  it('opens from its trigger as a labelled, described dialog', async () => {
    const { user } = renderUi(<Example />);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Apri' }));
    const sheet = screen.getByRole('dialog', { name: 'Aggiungi al piano' });
    expect(sheet).toHaveAccessibleDescription('Scegli il giorno');
    expect(within(sheet).getByText('Contenuto')).toBeInTheDocument();
  });

  it('closes with the translated close button, Escape and a footer action', async () => {
    const { user } = renderUi(<Example />);
    const open = screen.getByRole('button', { name: 'Apri' });

    await user.click(open);
    await user.click(screen.getByRole('button', { name: 'Chiudi' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    await user.click(open);
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();

    await user.click(open);
    await user.click(screen.getByRole('button', { name: 'Conferma' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    // Focus goes back to the trigger.
    expect(open).toHaveFocus();
  });

  it('is a bottom sheet on phones and a side panel on desktop', async () => {
    const { user } = renderUi(<Example />);
    await user.click(screen.getByRole('button', { name: 'Apri' }));
    const sheet = screen.getByRole('dialog');
    expect(sheet).toHaveClass('bottom-0', 'rounded-t-3xl', 'md:right-0', 'md:inset-y-0');
  });
});

describe('Dialog', () => {
  it('asks for a decision and closes from the footer', async () => {
    const { user } = renderUi(
      <Dialog
        trigger={<Button variant="danger">Elimina</Button>}
        title="Eliminare la ricetta?"
        footer={
          <DialogClose asChild>
            <Button variant="secondary">Annulla</Button>
          </DialogClose>
        }
      />,
    );
    await user.click(screen.getByRole('button', { name: 'Elimina' }));
    const dialog = screen.getByRole('dialog', { name: 'Eliminare la ricetta?' });
    expect(dialog).toHaveClass('md:top-1/2', 'bottom-0');
    await user.click(within(dialog).getByRole('button', { name: 'Annulla' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('can be controlled', () => {
    renderUi(<Dialog open title="Errore" description="Ricetta bloccata" />);
    expect(screen.getByRole('dialog', { name: 'Errore' })).toHaveAccessibleDescription('Ricetta bloccata');
  });
});
