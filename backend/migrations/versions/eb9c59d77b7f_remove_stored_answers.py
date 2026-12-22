"""remove stored answers

Revision ID: eb9c59d77b7f
Revises: 351d86d08fb8
Create Date: 2026-12-22 15:07:13.071513

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "eb9c59d77b7f"
down_revision: str | Sequence[str] | None = "351d86d08fb8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RULE = "ck_completion_result_only_for_exercise"


def upgrade() -> None:
    op.drop_constraint(op.f(RULE), "completion", type_="check")
    op.drop_index(
        op.f("uq_completion_one_answer_per_exercise"),
        table_name="completion",
        postgresql_where="(answer IS NOT NULL)",
    )
    op.drop_column("completion", "answer")
    op.create_check_constraint(
        op.f(RULE),
        "completion",
        "exercise_id IS NOT NULL OR "
        "(num_nonnulls(score, confidence) = 0 AND NOT dont_know)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f(RULE), "completion", type_="check")
    op.add_column(
        "completion",
        sa.Column(
            "answer",
            postgresql.JSONB(astext_type=sa.Text()),
            autoincrement=False,
            nullable=True,
        ),
    )
    op.create_index(
        op.f("uq_completion_one_answer_per_exercise"),
        "completion",
        ["exercise_id"],
        unique=True,
        postgresql_where="(answer IS NOT NULL)",
    )
    op.create_check_constraint(
        op.f(RULE),
        "completion",
        "exercise_id IS NOT NULL OR "
        "(num_nonnulls(score, confidence, answer) = 0 AND NOT dont_know)",
    )
