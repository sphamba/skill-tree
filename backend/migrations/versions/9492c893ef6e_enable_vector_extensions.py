"""enable vector extensions

Revision ID: 9492c893ef6e
Revises:
Create Date: 2026-12-21 22:17:37.280868

"""

from collections.abc import Sequence

from alembic import op

revision: str = "9492c893ef6e"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vchord CASCADE")


def downgrade() -> None:
    op.execute("DROP EXTENSION IF EXISTS vchord")
    op.execute("DROP EXTENSION IF EXISTS vector")
