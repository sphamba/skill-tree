"""Give the built frontend and the API on one address: python -m api.deploy"""

import signal
import sys
from pathlib import Path

import uvicorn
from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    HTTPException,
    Request,
    Response,
    status,
)
from starlette.middleware.gzip import (
    DEFAULT_EXCLUDED_CONTENT_TYPES,
    GZipMiddleware,
)

from api.config import ROOT, get_settings
from api.main import app

FRONTEND = ROOT / "frontend" / "dist" / "spa"


def cache_page(request: Request, response: Response) -> None:
    """The browser must ask for the page each time, so that it finds a new version."""
    if f"{request.url.path}/".startswith("/api/"):
        raise HTTPException(status.HTTP_404_NOT_FOUND)
    response.headers["Cache-Control"] = "no-cache"


def cache_asset(response: Response) -> None:
    """The name of an asset contains a hash of its content."""
    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"


def add_frontend(app: FastAPI, folder: Path) -> None:
    pages = APIRouter(dependencies=[Depends(cache_page)])
    pages.frontend("/", directory=folder, fallback="index.html", check_dir=True)
    assets = APIRouter(dependencies=[Depends(cache_asset)])
    assets.frontend(
        "/assets", directory=folder / "assets", fallback=None, check_dir=True
    )
    app.include_router(pages)
    app.include_router(assets)
    app.add_middleware(
        GZipMiddleware,
        compresslevel=6,
        exclude_content_types=(
            *DEFAULT_EXCLUDED_CONTENT_TYPES,
            "application/json",
            "application/pdf",
        ),
    )


def main() -> None:
    try:
        add_frontend(app, FRONTEND)
    except RuntimeError as error:
        sys.exit(f"The built frontend is not available. Run make deploy. {error}")

    settings = get_settings()
    host, port = settings.app_host, settings.frontend_port
    config = uvicorn.Config(app, host=str(host), port=port)
    # The start continues interrupted work. A second process must stop before that.
    socket = config.bind_socket()
    name = f"[{host}]" if host.version == 6 else host
    message = f"Open http://{name}:{port}"
    if host.is_unspecified:
        message = f"Open http://localhost:{port}, or the IP or name of this computer."
    print(message, flush=True)
    # Uvicorn has its own handler, and sends the signal again after a complete stop.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    uvicorn.Server(config).run(sockets=[socket])


if __name__ == "__main__":
    main()
