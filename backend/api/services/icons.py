import asyncio
import hashlib
import logging

from sqlalchemy.orm import defer
from sqlmodel import col, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from api.config import get_settings
from api.db import get_engine
from api.models import Concept, Subject, Theme
from api.services.claude_code import UsageLimitError
from api.services.drawings import draw
from api.services.sources import SourceNotFoundError, find_file

logger = logging.getLogger(__name__)


def describe_concept(title: str, description: str, theme: str, subject: str) -> str:
    return f"Concept: {title}\n{description}\nTheme: {theme}\nSubject: {subject}"


async def add_missing_icons(subject_id: int) -> None:
    """Draw icons for the subject, its themes and its concepts.

    A failure is only logged, because the app can work without the icon.
    """
    async with AsyncSession(get_engine()) as session:
        subject = await session.get_one(Subject, subject_id)
        themes = (
            await session.exec(
                select(Theme)
                .where(Theme.subject_id == subject_id)
                .order_by(col(Theme.position), col(Theme.id))
            )
        ).all()
        concepts = (
            await session.exec(
                select(Concept, Theme.title)
                .join(Theme)
                .where(Theme.subject_id == subject_id)
                .options(defer(Concept.embedding))  # ty: ignore[invalid-argument-type]
                .order_by(col(Concept.id))
            )
        ).all()
    requests: list[tuple[Subject | Theme | Concept, str]] = [
        (subject, f"Subject: {subject.title}\n{subject.description}"),
        *(
            (theme, f"Theme: {theme.title}\nSubject: {subject.title}")
            for theme in themes
        ),
        *(
            (
                concept,
                describe_concept(
                    concept.title, concept.description, theme, subject.title
                ),
            )
            for concept, theme in concepts
        ),
    ]

    async def add(row: Subject | Theme | Concept, request: str) -> None:
        try:
            await _save(row, await draw("icon", request))
        except UsageLimitError:
            raise
        except Exception as error:
            logger.warning("No icon for %s: %s", row.title, error)
        else:
            logger.info("Icon added: %s", row.title)

    try:
        async with asyncio.TaskGroup() as group:
            for row, request in requests:
                if row.icon_path is None:
                    group.create_task(add(row, request))
    except ExceptionGroup as errors:
        raise errors.exceptions[0] from errors


async def save_icon(svg: str) -> str:
    """Return the path of the file in the storage folder."""
    path = f"icons/{hashlib.sha256(svg.encode()).hexdigest()}.svg"
    file = get_settings().storage_dir / path

    def write() -> None:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(svg, encoding="utf-8")

    await asyncio.to_thread(write)
    return path


async def _save(row: Subject | Theme | Concept, svg: str) -> None:
    path = await save_icon(svg)
    table = type(row)
    async with AsyncSession(get_engine()) as session:
        await session.exec(
            update(table)
            .where(col(table.id) == row.id, col(table.icon_path).is_(None))
            .values(icon_path=path)
        )
        await session.commit()


async def read_icon(path: str | None) -> str | None:
    """Return the SVG text, or None if the icon does not exist."""
    if path is None:
        return None
    try:
        file = await find_file(path)
    except SourceNotFoundError:
        return None
    return await asyncio.to_thread(file.read_text, encoding="utf-8")
