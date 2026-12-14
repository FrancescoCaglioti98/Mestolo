"""Pantry event: the product's fields as they were before the event (FIX-14).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-14 10:00:00.000000

An answer that changes the product row (the margin calibrated, the expiry date removed
by a "finished") keeps the old values in its event, so that undoing it (the "Annulla"
of a card's "finito") puts the product back exactly as it was (PIANO.md §4.8, "nel
dubbio stimare meno": a lost expiry date makes the estimate more optimistic;
docs/DECISIONI.md, FIX-14). The upgrade only adds two nullable columns; the downgrade
drops them with SQLite's own ``ALTER TABLE ... DROP COLUMN`` (as 0002): no index,
constraint or trigger uses them, and the table keeps the schema of revision 0003.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("pantry_event", schema=None) as batch_op:
        batch_op.add_column(sa.Column("margin_before", sa.Float(), nullable=True))
        batch_op.add_column(sa.Column("expires_on_before", sa.Date(), nullable=True))


def downgrade() -> None:
    op.execute("ALTER TABLE pantry_event DROP COLUMN expires_on_before")
    op.execute("ALTER TABLE pantry_event DROP COLUMN margin_before")
