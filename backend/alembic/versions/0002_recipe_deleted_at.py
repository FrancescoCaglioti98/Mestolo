"""Recipe deleted_at: deleting a recipe hides it and keeps its history (FIX-8).

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-11 16:38:57.272704

A deleted recipe keeps its row, lines, steps and ratings, so the past meals keep
their recipe (statistics, pantry uses of PIANO.md §4.8); ``deleted_at`` hides it
everywhere (docs/DECISIONI.md, FIX-8). The upgrade only adds a column (no table
rebuild); the downgrade drops it with SQLite's own ``ALTER TABLE ... DROP COLUMN``
(SQLite >= 3.35), not with a batch rebuild: the column has no index, constraint or
trigger, and the table keeps exactly the schema of revision 0001 (a batch rebuild
would rewrite its ``CREATE TABLE`` and needs ``recipe_fts_triggers_suspended``).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("recipe", schema=None) as batch_op:
        batch_op.add_column(sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.execute("ALTER TABLE recipe DROP COLUMN deleted_at")
