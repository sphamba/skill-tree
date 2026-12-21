from psycopg.errors import CheckViolation
from sqlalchemy.exc import IntegrityError
from sqlmodel.ext.asyncio.session import AsyncSession

from api.models import Concept, ConceptParent, ConceptPrerequisite, Theme


class CycleError(ValueError):
    pass


async def add_requirement(
    session: AsyncSession, concept_id: int, required_id: int
) -> ConceptParent | ConceptPrerequisite:
    """Make one concept necessary for another.

    The link is a parent in the same theme, and a prerequisite in a different theme.
    A database trigger refuses a link that makes a cycle.
    """
    concept = await session.get_one(Concept, concept_id)
    required = await session.get_one(Concept, required_id)
    if concept_id == required_id:
        raise CycleError(f'"{concept.title}" cannot require itself.')

    if concept.theme_id == required.theme_id:
        link = ConceptParent(
            concept_id=concept_id, parent_id=required_id, theme_id=concept.theme_id
        )
    else:
        theme = await session.get_one(Theme, concept.theme_id)
        link = ConceptPrerequisite(
            concept_id=concept_id,
            prerequisite_id=required_id,
            theme_id=concept.theme_id,
            prerequisite_theme_id=required.theme_id,
            subject_id=theme.subject_id,
        )
    try:
        async with session.begin_nested():
            session.add(link)
    except IntegrityError as error:
        if (
            not isinstance(error.orig, CheckViolation)
            or error.orig.diag.constraint_name != "concept_cycle"
        ):
            raise
        raise CycleError(
            f'"{concept.title}" cannot require "{required.title}": this makes a cycle.'
        ) from error
    return link
