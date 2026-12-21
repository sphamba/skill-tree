from pathlib import Path

import pytest

from api.config import ENV_FILE, ConfigurationError, Settings, get_settings

PASSWORD = "p@ss%word"  # noqa: S105


def test_env_file_is_in_repository_root() -> None:
    assert ENV_FILE == Path(__file__).parents[2] / ".env"


def test_empty_model_variables_are_none() -> None:
    settings = get_settings()
    assert settings.llm_endpoint is None
    assert settings.llm_effort is None
    assert settings.llm_api_key is None


def test_environment_overrides_env_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_MODEL=from-file\nPOSTGRES_HOST=from-file\nOTHER=ignored\n")
    monkeypatch.delenv("LLM_MODEL")
    monkeypatch.setenv("POSTGRES_HOST", "from-environment")
    for name in ("POSTGRES_USER", "POSTGRES_PASSWORD"):
        monkeypatch.setenv(name, PASSWORD)
    monkeypatch.setenv("POSTGRES_PORT", "5432")
    settings = Settings(_env_file=env_file)
    assert settings.llm_model == "from-file"
    assert settings.postgres_host == "from-environment"
    assert PASSWORD not in repr(settings.postgres_password)
    assert settings.database_url.password == PASSWORD


def test_missing_variable_raises_configuration_error() -> None:
    with pytest.raises(ConfigurationError, match="LLM_ENDPOINT is not set"):
        get_settings().require("llm_endpoint")


def test_relative_storage_folder_is_in_repository_root(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STORAGE_DIR", "./files")
    assert get_settings().storage_dir == ENV_FILE.parent / "files"
    get_settings.cache_clear()
    monkeypatch.setenv("STORAGE_DIR", "/data/files")
    assert get_settings().storage_dir == Path("/data/files")
