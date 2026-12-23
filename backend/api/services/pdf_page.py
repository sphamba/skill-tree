"""Draws a page of a PDF file: python -m api.services.pdf_page file.pdf 1600 3

Without a page number, it prints the number of pages. This is a separate process,
because a damaged file can stop PDFium or use much memory, and PDFium is not
thread-safe.
"""

import resource
import sys
from enum import IntEnum

MAX_MEMORY = 2 * 1024**3


class ExitCode(IntEnum):
    DAMAGED = 3
    NEEDS_PASSWORD = 4
    NO_PAGE = 5


def main(path: str, size: str, number: str | None = None) -> None:
    import pypdfium2
    from pypdfium2.raw import FPDF_ERR_PASSWORD

    # macOS refuses a limit for the address space.
    if sys.platform != "darwin":
        resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY, MAX_MEMORY))
    try:
        document = pypdfium2.PdfDocument(path)
    except pypdfium2.PdfiumError as error:
        needs_password = error.err_code == FPDF_ERR_PASSWORD
        sys.exit(ExitCode.NEEDS_PASSWORD if needs_password else ExitCode.DAMAGED)
    if number is None:
        print(len(document))
        return
    if not 1 <= int(number) <= len(document):
        sys.exit(ExitCode.NO_PAGE)
    page = document[int(number) - 1]
    image = page.render(scale=int(size) / max(page.get_size())).to_pil()
    image.convert("RGB").save(sys.stdout.buffer, "JPEG", quality=85)


if __name__ == "__main__":
    main(*sys.argv[1:])
