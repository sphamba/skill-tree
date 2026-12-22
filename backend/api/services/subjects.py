import asyncio
import logging

from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from api.config import get_settings
from api.models import Concept, Exercise, Ingestion, Subject, Theme
from api.services import content, ingestion

logger = logging.getLogger(__name__)


async def delete_subject(session: AsyncSession, subject_id: int) -> None:
    """Stop the work for the subject, delete it with its content, commit, and delete its
    icons. The documents stay in the library."""
    # A new ingestion waits for this lock. Then the database refuses it.
    subject = await session.get_one(Subject, subject_id, with_for_update=True)
    themes = select(Theme.id).where(Theme.subject_id == subject_id)
    concepts = select(Concept.id).where(col(Concept.theme_id).in_(themes))
    exercises = select(Exercise.id).where(col(Exercise.concept_id).in_(concepts))
    ingestions = select(Ingestion.id).where(Ingestion.subject_id == subject_id)
    ingestion_ids, concept_ids, exercise_ids = [
        [key for key in await session.exec(ids) if key]
        for ids in (ingestions, concepts, exercises)
    ]

    async def stop_work() -> None:
        if ingestion_ids:
            await ingestion.stop(*ingestion_ids)
        await content.stop_work(concept_ids, exercise_ids)

    await stop_work()
    icons = [
        select(Subject.icon_path).where(Subject.id == subject_id),
        select(Theme.icon_path).where(Theme.subject_id == subject_id),
        select(Concept.icon_path).where(col(Concept.theme_id).in_(themes)),
    ]
    paths = {path for query in icons for path in await session.exec(query) if path}
    await session.delete(subject)
    await session.commit()
    # A request can start new work before the deletion is complete.
    await stop_work()

    # Equal icons have one file, so a different subject can use it.
    for table in (Subject, Theme, Concept):
        used = select(table.icon_path).where(col(table.icon_path).in_(paths))
        paths = paths.difference(await session.exec(used))
    for path in paths:
        file = get_settings().storage_dir / path
        try:
            await asyncio.to_thread(file.unlink, missing_ok=True)
        except OSError:
            logger.exception("Cannot delete the file %s", file)
