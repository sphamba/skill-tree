"""reject concept cycles

Revision ID: 8f0c1d6e2a47
Revises: b57f171db6f9
Create Date: 2026-12-21 23:40:00.000000

"""

from collections.abc import Sequence

from alembic import op

revision: str = "8f0c1d6e2a47"
down_revision: str | Sequence[str] | None = "b57f171db6f9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LINKS = {"concept_parent": "parent_id", "concept_prerequisite": "prerequisite_id"}


def upgrade() -> None:
    # The lock on the subject prevents two parallel links that make a cycle together.
    # UNION removes duplicates, so the search visits each concept of a diamond once.
    op.execute("""
        CREATE FUNCTION reject_concept_cycle() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            required integer := (to_jsonb(NEW) ->> TG_ARGV[0])::integer;
        BEGIN
            PERFORM 1 FROM subject
            WHERE id = (SELECT subject_id FROM theme WHERE id = NEW.theme_id)
            FOR NO KEY UPDATE;

            IF EXISTS (
                WITH RECURSIVE link AS (
                    SELECT concept_id, parent_id AS required_id FROM concept_parent
                    UNION ALL
                    SELECT concept_id, prerequisite_id FROM concept_prerequisite
                ), ancestor AS (
                    SELECT required AS id
                    UNION
                    SELECT link.required_id
                    FROM link JOIN ancestor ON link.concept_id = ancestor.id
                )
                SELECT 1 FROM ancestor WHERE id = NEW.concept_id
            ) THEN
                RAISE EXCEPTION 'concept % cannot require concept %: cycle',
                    NEW.concept_id, required
                    USING ERRCODE = 'check_violation', CONSTRAINT = 'concept_cycle';
            END IF;
            RETURN NULL;
        END
        $$
    """)
    for table, column in LINKS.items():
        op.execute(f"""
            CREATE TRIGGER reject_concept_cycle
            AFTER INSERT OR UPDATE ON {table}
            FOR EACH ROW EXECUTE FUNCTION reject_concept_cycle('{column}')
        """)


def downgrade() -> None:
    for table in LINKS:
        op.execute(f"DROP TRIGGER reject_concept_cycle ON {table}")
    op.execute("DROP FUNCTION reject_concept_cycle()")
