import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request, status
from fastapi.responses import JSONResponse
from openai import OpenAIError
from sqlalchemy.exc import SQLAlchemyError

from api.config import ConfigurationError
from api.db import get_engine, when_available
from api.services import content, ingestion
from api.views import concepts, exercises, health, ingestions, sources, subjects

logger = logging.getLogger(__name__)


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
)

api_router = APIRouter(prefix="/api")
for view in (health, subjects, concepts, exercises, sources, ingestions):
    api_router.include_router(view.router)
app.include_router(api_router)


@app.exception_handler(ingestion.IngestionStateError)
@app.exception_handler(content.ContentStateError)
async def handle_wrong_state(request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status.HTTP_409_CONFLICT)


@app.exception_handler(ConfigurationError)
@app.exception_handler(OpenAIError)
async def handle_service_error(request: Request, error: Exception) -> JSONResponse:
    logger.warning("A model service is not available: %s", error)
    return JSONResponse({"detail": str(error)}, status.HTTP_503_SERVICE_UNAVAILABLE)
