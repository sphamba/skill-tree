"""Shows the pages of a document that has no saved pages. See ADR 0012."""

import asyncio
import logging
import os
from functools import lru_cache
from pathlib import Path

from api.services.conversion import BACKEND, IMAGE_SIZE
from api.services.pdf_page import ExitCode
from api.services.sandbox import ENVIRONMENT, PACKAGES, PYTHON_COMMAND
from api.services.sources import SourceNotFoundError

logger = logging.getLogger(__name__)

TIMEOUT = 15  # seconds
PARALLEL_DRAWINGS = 2


class UnreadablePdfError(ValueError):
    pass


@lru_cache
def drawing_limit() -> asyncio.Semaphore:
    return asyncio.Semaphore(PARALLEL_DRAWINGS)


async def count_pages(pdf: Path) -> int:
    return int(await _run(pdf))


async def draw_page(pdf: Path, page_number: int) -> bytes:
    """Return the page as a JPEG image."""
    return await _run(pdf, page_number)


async def _run(pdf: Path, *page_number: int) -> bytes:
    async with drawing_limit():
        process = await asyncio.create_subprocess_exec(
            *PYTHON_COMMAND,
            "-m",
            "api.services.pdf_page",
            str(pdf),
            str(IMAGE_SIZE),
            *map(str, page_number),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=ENVIRONMENT | {"PYTHONPATH": f"{PACKAGES}{os.pathsep}{BACKEND}"},
        )
        try:
            async with asyncio.timeout(TIMEOUT):
                output, errors = await process.communicate()
        except TimeoutError:
            raise UnreadablePdfError(
                f"The app cannot show this page in {TIMEOUT} seconds."
            ) from None
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
    match process.returncode:
        case 0:
            return output
        case ExitCode.NO_PAGE:
            raise SourceNotFoundError("Page not found")
        case ExitCode.NEEDS_PASSWORD:
            raise UnreadablePdfError(
                "This PDF has a password. The app cannot show its pages."
            )
        case ExitCode.DAMAGED:
            raise UnreadablePdfError(
                "This PDF is damaged. The app cannot show its pages."
            )
    logger.warning("Cannot draw %s: %s", pdf, errors.decode(errors="replace")[-2000:])
    raise UnreadablePdfError("The app cannot show this page.")
