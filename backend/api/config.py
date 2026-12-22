from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import AfterValidator, BeforeValidator, PositiveInt, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env"

EmptyIsNone = BeforeValidator(lambda value: value or None)
RootPath = Annotated[Path, AfterValidator(lambda path: ROOT / path)]
OptionalStr = Annotated[str | None, EmptyIsNone]
OptionalSecret = Annotated[SecretStr | None, EmptyIsNone]


class ConfigurationError(RuntimeError):
    pass


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    postgres_user: str
    postgres_password: SecretStr
    postgres_db: str
    postgres_host: str
    postgres_port: int

    storage_dir: RootPath = ROOT / "storage"

    llm_endpoint: OptionalStr = None
    llm_model: OptionalStr = None
    llm_effort: OptionalStr = None
    llm_api_key: OptionalSecret = None

    orchestrator_model: OptionalStr = None
    orchestrator_effort: OptionalStr = None
    ingestion_parallel_calls: PositiveInt = 3

    embedding_endpoint: OptionalStr = None
    embedding_model: OptionalStr = None
    embedding_api_key: OptionalSecret = None

    reranker_endpoint: OptionalStr = None
    reranker_model: OptionalStr = None
    reranker_api_key: OptionalSecret = None

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    def require(self, name: str) -> str:
        value = getattr(self, name)
        if value is None:
            raise ConfigurationError(
                f"{name.upper()} is not set. Set it in .env or in the environment."
            )
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
