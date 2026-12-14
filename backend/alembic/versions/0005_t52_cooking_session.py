"""Cooking session: a "Cucina ora" outside the plan (T52).

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-14 12:00:00.000000

A recipe cooked with the cooking mode when it is not in the plan has no slot: it is
one row of ``cooking_session`` with the servings cooked and the recipe's dose of that
moment (PIANO.md §4.10, §0 D11). The pantry counts it as a use (``source="cooking"``),
the recipe's statistics as a cooking (docs/DECISIONI.md, T52). A new table only: no
existing table is rebuilt.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "cooking_session",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("recipe_id", sa.Integer(), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("cooked_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("servings", sa.Integer(), nullable=False),
        sa.Column("recipe_servings", sa.Integer(), nullable=False),
        sa.Column("lines", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("rating_id", sa.Integer(), nullable=True),
        sa.Column("dismissed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["rating_id"],
            ["rating.id"],
            name=op.f("fk_cooking_session_rating_id_rating"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["recipe_id"],
            ["recipe.id"],
            name=op.f("fk_cooking_session_recipe_id_recipe"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cooking_session")),
    )
    with op.batch_alter_table("cooking_session", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_cooking_session_date"), ["date"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_cooking_session_recipe_id"), ["recipe_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("cooking_session", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_cooking_session_recipe_id"))
        batch_op.drop_index(batch_op.f("ix_cooking_session_date"))
    op.drop_table("cooking_session")
