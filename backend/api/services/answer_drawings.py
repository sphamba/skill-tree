import asyncio
from io import BytesIO
from uuid import uuid4

from PIL import Image

from api.config import get_settings
from api.services.completions import delete_file

MAX_SIDE = 2048
MIN_CONTRAST = 64


class DrawingError(ValueError):
    pass


async def read_drawing(data: bytes) -> bytes | None:
    """Return a new PNG on a white background, or None if the drawing is empty."""
    return await asyncio.to_thread(_read, data)


def _read(data: bytes) -> bytes | None:
    try:
        # This reads only the header, so the size is known before the decoding.
        with Image.open(BytesIO(data), formats=["PNG"]) as image:
            if max(image.size) > MAX_SIDE:
                raise DrawingError(
                    f"The drawing is larger than {MAX_SIDE} by {MAX_SIDE} pixels."
                )
            drawing = image.convert("RGBA")
    except DrawingError:
        raise
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise DrawingError("The drawing is not a valid PNG image.") from error

    if len(drawing.getcolors(maxcolors=1) or ()) == 1:
        return None
    page = Image.new("RGBA", drawing.size, "white")
    page.alpha_composite(drawing)
    darkest, lightest = page.convert("L").getextrema()
    if lightest - darkest < MIN_CONTRAST:  # ty: ignore[unsupported-operator]
        raise DrawingError("The drawing has no visible lines. Draw with a dark color.")
    # The new image contains only pixels, without the metadata of the upload.
    output = BytesIO()
    page.convert("RGB").save(output, "PNG")
    return output.getvalue()


async def store_drawing(png: bytes) -> str:
    """Return the path of the new file, relative to the storage folder."""
    stored_path = f"answers/{uuid4().hex}.png"
    path = get_settings().storage_dir / stored_path
    await asyncio.to_thread(path.parent.mkdir, parents=True, exist_ok=True)
    try:
        await asyncio.to_thread(path.write_bytes, png)
    except BaseException:
        await delete_file(stored_path)
        raise
    return stored_path
