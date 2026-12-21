from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from api.db import get_engine
from api.views import health


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
    engine = get_engine()
    yield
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
api_router.include_router(health.router)
app.include_router(api_router)
