"""add exercise variants

Revision ID: c4a7e1d90b35
Revises: eb9c59d77b7f
Create Date: 2026-12-22 18:20:41.310275

"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c4a7e1d90b35"
down_revision: str | Sequence[str] | None = "eb9c59d77b7f"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _answer_type(expression: str) -> sa.Column[str]:
    return sa.Column(
        "answer_type",
        sqlmodel.sql.sqltypes.AutoString(),
        sa.Computed(expression, persisted=True),
        nullable=False,
    )


def upgrade() -> None:
    for name in ("question", "variant", "previous_variant"):
        op.add_column("exercise", sa.Column(name, postgresql.JSONB(), nullable=True))
    op.add_column(
        "exercise",
        sa.Column("script", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    )
    op.add_column(
        "exercise",
        sa.Column("variant_number", sa.Integer(), nullable=False, server_default="0"),
    )
    op.alter_column("exercise", "variant_number", server_default=None)
    op.execute("UPDATE exercise SET question = content -> 'question'")
    op.alter_column("exercise", "question", nullable=False)
    for name in ("answer_type", "origin", "content"):
        op.drop_column("exercise", name)
    op.add_column("exercise", _answer_type("question ->> 'answer_type'"))


def downgrade() -> None:
    """Keep only the first variant of each exercise."""
    op.add_column("exercise", sa.Column("content", postgresql.JSONB(), nullable=True))
    op.execute(
        "UPDATE exercise SET content = "
        "jsonb_build_object('origin', 'fixed', 'question', question)"
    )
    op.alter_column("exercise", "content", nullable=False)
    for name in (
        "answer_type",
        "question",
        "script",
        "variant",
        "previous_variant",
        "variant_number",
    ):
        op.drop_column("exercise", name)
    op.add_column(
        "exercise",
        sa.Column(
            "origin",
            sqlmodel.sql.sqltypes.AutoString(),
            sa.Computed("content ->> 'origin'", persisted=True),
            nullable=False,
        ),
    )
    op.add_column(
        "exercise",
        _answer_type(
            "coalesce(content ->> 'answer_type', "
            "content -> 'question' ->> 'answer_type')"
        ),
    )
