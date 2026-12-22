"""Ingest a local file from the command line: make ingest file=... subject=..."""

import argparse
import asyncio
import logging
from pathlib import Path

from sqlmodel import col, select

from api.db import get_engine
from api.models import Ingestion, IngestionPage, SourcePart, Subject
from api.models.ingestion import IngestionStep
from api.services import ingestion as service
from api.services.sources import store_file

QUESTION = "a: approve, r: reject, a number: condense, f: retry pages, q: quit > "


async def open_ingestion(file: Path, title: str, language: str) -> int:
    async with service.new_session() as session:
        source = await store_file(session, file)
        subjects = await session.exec(select(Subject).where(Subject.title == title))
        subject = subjects.first()
        if not subject:
            subject = Subject(title=title, language=language)
            session.add(subject)
            await session.commit()
        if subject.id is None or source.id is None:
            raise ValueError("The subject or the source was not saved.")
        found = await session.exec(
            select(Ingestion).where(
                Ingestion.subject_id == subject.id,
                Ingestion.source_id == source.id,
                col(Ingestion.step).in_(service.OPEN_STEPS),
            )
        )
        ingestion = found.first()
        if not ingestion:
            ingestion = await service.create_ingestion(session, subject.id, source.id)
        elif ingestion.error and ingestion.step != IngestionStep.REVIEW:
            await service.resume(session, ingestion.id or 0)
        return ingestion.id or 0


async def show(ingestion_id: int) -> IngestionStep:
    async with service.new_session() as session:
        ingestion = await session.get_one(Ingestion, ingestion_id)
        draft = ingestion.draft
        tree = await service.load_tree(session, ingestion.subject_id, draft)
        failed = await session.exec(
            select(SourcePart.page_number, IngestionPage.error)
            .join(IngestionPage)
            .where(
                IngestionPage.ingestion_id == ingestion_id,
                col(IngestionPage.error).is_not(None),
            )
        )
        if ingestion.step == IngestionStep.REVIEW:
            print(f"\n{tree.outline(descriptions=True)}\n")
            print(
                f"{len(draft.concepts)} new concepts, {len(draft.edits)} changed "
                f"concepts, {len(draft.exercises)} exercises found"
            )
            for number, error in failed:
                print(f"Page {number} failed: {error}")
        print(f"Ingestion {ingestion_id}: {ingestion.step}")
        if ingestion.error:
            print(ingestion.error)
        return ingestion.step


async def review(ingestion_id: int) -> bool:
    """Return False if the user quits."""
    answer = (await asyncio.to_thread(input, QUESTION)).strip().lower()
    async with service.new_session() as session:
        try:
            if answer == "a":
                await service.approve(session, ingestion_id)
            elif answer == "r":
                await service.reject(session, ingestion_id)
            elif answer == "f":
                await service.resume(session, ingestion_id)
            elif answer.isdecimal() and int(answer) > 0:
                await service.condense(session, ingestion_id, int(answer))
        except service.IngestionStateError as error:
            print(error)
    return answer != "q"


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("subject")
    parser.add_argument("--language", default="English")
    arguments = parser.parse_args()
    logging.basicConfig(format="%(asctime)s %(message)s")
    logging.getLogger("api").setLevel(logging.INFO)
    try:
        ingestion_id = await open_ingestion(
            arguments.file, arguments.subject, arguments.language
        )
        await service.run(ingestion_id)
        while await show(ingestion_id) == IngestionStep.REVIEW:
            if not await review(ingestion_id):
                break
            await service.run(ingestion_id)
    except service.IngestionStateError as error:
        parser.exit(1, f"{error}\n")
    finally:
        await get_engine().dispose()


if __name__ == "__main__":
    asyncio.run(main())
