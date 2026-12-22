import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from ipaddress import ip_address
from urllib.parse import urlsplit

from fastapi import APIRouter, FastAPI, Request, status
from fastapi.responses import JSONResponse
from openai import OpenAIError
from psycopg.errors import ForeignKeyViolation
from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError
from starlette.types import ASGIApp, Receive, Scope, Send

from api.config import ConfigurationError, get_settings
from api.db import get_engine, when_available
from api.services import content, ingestion
from api.services.variants import VariantChangedError
from api.views import concepts, exercises, health, ingestions, sources, subjects

logger = logging.getLogger(__name__)

# The routes for files and drawings have their own limits.
MAX_BODY_SIZE = 64 * 1024
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class AccessMiddleware:
    """Refuse unknown host names (DNS rebinding) and changes from other websites."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        app = self.app
        if scope["type"] == "http":
            request = Request(scope)
            origin = request.headers.get("origin")
            host = _host_name(f"//{request.headers.get('host', '')}")
            if host is None or not _is_allowed(host):
                app = _forbidden("The host name is not in ALLOWED_HOSTS.")
            elif (
                request.method not in SAFE_METHODS
                and origin is not None
                and _host_name(origin) != host
            ):
                app = _forbidden("The request comes from a different website.")
        await app(scope, receive, send)


def _host_name(url: str) -> str | None:
    """Ignore the port, because a reverse proxy can remove it from the Host header."""
    try:
        return urlsplit(url).hostname
    except ValueError:
        return None


def _is_allowed(host: str) -> bool:
    """Permit each IP address, because DNS rebinding needs a name."""
    try:
        ip_address(host)
    except ValueError:
        return host.removesuffix(".") in get_settings().known_hosts
    return True


def _forbidden(detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail}, status.HTTP_403_FORBIDDEN)


async def continue_work() -> None:
    try:
        await when_available(ingestion.start_interrupted)
        await when_available(content.start_interrupted)
    except SQLAlchemyError as error:
        logger.warning("Cannot continue the interrupted work: %s", error)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    engine = get_engine()
    work = asyncio.create_task(continue_work())
    yield
    work.cancel()
    await asyncio.gather(work, return_exceptions=True)
    await ingestion.stop()
    await content.stop()
    await engine.dispose()


app = FastAPI(
    title="Skill Tree API",
    lifespan=lifespan,
    openapi_url="/api/openapi.json",
    docs_url="/api/docs",
    redoc_url=None,
    swagger_ui_oauth2_redirect_url=None,
    max_body_size=MAX_BODY_SIZE,
)
app.add_middleware(AccessMiddleware)

api_router = APIRouter(prefix="/api")
for view in (health, subjects, concepts, exercises, sources, ingestions):
    api_router.include_router(view.router)
app.include_router(api_router)


@app.exception_handler(ingestion.IngestionStateError)
@app.exception_handler(content.ContentStateError)
@app.exception_handler(VariantChangedError)
async def handle_wrong_state(request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status.HTTP_409_CONFLICT)


@app.exception_handler(DataError)
async def handle_refused_value(request: Request, error: Exception) -> JSONResponse:
    logger.warning("The database refused a value: %s", error)
    return JSONResponse(
        {"detail": "The request has a value that the database cannot store."},
        status.HTTP_422_UNPROCESSABLE_CONTENT,
    )


@app.exception_handler(IntegrityError)
async def handle_deleted_item(request: Request, error: IntegrityError) -> JSONResponse:
    if not isinstance(error.orig, ForeignKeyViolation):
        raise error
    return JSONResponse(
        {"detail": "The item was deleted or replaced at the same time."},
        status.HTTP_409_CONFLICT,
    )


@app.exception_handler(ConfigurationError)
@app.exception_handler(OpenAIError)
async def handle_service_error(request: Request, error: Exception) -> JSONResponse:
    logger.warning("A model service is not available: %s", error)
    return JSONResponse({"detail": str(error)}, status.HTTP_503_SERVICE_UNAVAILABLE)
