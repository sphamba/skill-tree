"""add concept reports

Revision ID: a6d2f4b81c09
Revises: c4a7e1d90b35
Create Date: 2026-12-23 13:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op

revision: str = "a6d2f4b81c09"
down_revision: str | Sequence[str] | None = "c4a7e1d90b35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    for name in ("report", "report_error"):
        op.add_column(
            "concept",
            sa.Column(name, sqlmodel.sql.sqltypes.AutoString(), nullable=True),
        )


def downgrade() -> None:
    op.drop_column("concept", "report_error")
    op.drop_column("concept", "report")
