"""Meal dose: the recipe of a done meal as it was before a change (FIX-12, D11).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-11 18:00:00.000000

A done meal counts in the pantry with the recipe as it was when it was cooked
(PIANO.md §0 D11): before the lines or the servings of a recipe change, the services
keep the old version for the meals that may already have used it
(docs/DECISIONI.md, FIX-12). A new table only: no existing table is rebuilt.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "meal_dose",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("slot_id", sa.Integer(), nullable=False),
        sa.Column("recipe_id", sa.Integer(), nullable=False),
        sa.Column("recipe_servings", sa.Integer(), nullable=False),
        sa.Column("lines", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("certain", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(
            ["recipe_id"],
            ["recipe.id"],
            name=op.f("fk_meal_dose_recipe_id_recipe"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["slot_id"],
            ["meal_slot.id"],
            name=op.f("fk_meal_dose_slot_id_meal_slot"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meal_dose")),
    )
    with op.batch_alter_table("meal_dose", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_meal_dose_slot_id"), ["slot_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("meal_dose", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_meal_dose_slot_id"))
    op.drop_table("meal_dose")
