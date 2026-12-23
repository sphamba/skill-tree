from functools import lru_cache
from ipaddress import IPv4Address
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import (
    AfterValidator,
    BeforeValidator,
    IPvAnyAddress,
    PositiveInt,
    SecretStr,
)
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env"

EmptyIsNone = BeforeValidator(lambda value: value or None)
RootPath = Annotated[Path, AfterValidator(lambda path: ROOT / path)]
OptionalStr = Annotated[str | None, EmptyIsNone]
OptionalSecret = Annotated[SecretStr | None, EmptyIsNone]
Provider = Literal["openai", "claude-code"]
OptionalProvider = Annotated[Provider | None, EmptyIsNone]


class ConfigurationError(RuntimeError):
    pass


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    postgres_user: str
    postgres_password: SecretStr
    postgres_db: str
    postgres_host: str
    postgres_port: int

    app_host: Annotated[
        IPvAnyAddress, BeforeValidator(lambda value: value or "127.0.0.1")
    ] = IPv4Address("127.0.0.1")
    frontend_port: Annotated[int, BeforeValidator(lambda value: value or 9000)] = 9000
    allowed_hosts: str = ""

    scripts_without_sandbox: bool = False

    storage_dir: RootPath = ROOT / "storage"

    llm_provider: Annotated[
        Provider, BeforeValidator(lambda value: value or "openai")
    ] = "openai"
    llm_endpoint: OptionalStr = None
    llm_model: OptionalStr = None
    llm_effort: OptionalStr = None
    llm_api_key: OptionalSecret = None

    reader_provider: OptionalProvider = None
    reader_endpoint: OptionalStr = None
    reader_api_key: OptionalSecret = None
    reader_model: OptionalStr = None
    reader_effort: OptionalStr = None

    orchestrator_provider: OptionalProvider = None
    orchestrator_endpoint: OptionalStr = None
    orchestrator_api_key: OptionalSecret = None
    orchestrator_model: OptionalStr = None
    orchestrator_effort: OptionalStr = None

    writer_provider: OptionalProvider = None
    writer_endpoint: OptionalStr = None
    writer_api_key: OptionalSecret = None
    writer_model: OptionalStr = None
    writer_effort: OptionalStr = None

    drawer_provider: OptionalProvider = None
    drawer_endpoint: OptionalStr = None
    drawer_api_key: OptionalSecret = None
    drawer_model: OptionalStr = None
    drawer_effort: OptionalStr = None

    recipe_provider: OptionalProvider = None
    recipe_endpoint: OptionalStr = None
    recipe_api_key: OptionalSecret = None
    recipe_model: OptionalStr = None
    recipe_effort: OptionalStr = None

    scorer_provider: OptionalProvider = None
    scorer_endpoint: OptionalStr = None
    scorer_api_key: OptionalSecret = None
    scorer_model: OptionalStr = None
    scorer_effort: OptionalStr = None

    parallel_calls: PositiveInt = 5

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

    @property
    def known_hosts(self) -> set[str]:
        names = ["localhost", *self.allowed_hosts.split(",")]
        hosts = (urlsplit(f"//{name.strip()}").hostname for name in names)
        return {host.removesuffix(".") for host in hosts if host}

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
