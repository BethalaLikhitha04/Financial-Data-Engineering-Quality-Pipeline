import pytest
from pydantic import ValidationError

from financial_pipeline.config import Settings


def test_settings_load_environment_and_blank_database_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("DATABASE_URL", "  ")
    monkeypatch.setenv("CSV_SOURCE_PATH", "custom/market.csv")

    settings = Settings(_env_file=None)

    assert settings.app_env == "test"
    assert settings.log_level == "DEBUG"
    assert settings.database_url is None
    assert str(settings.csv_source_path) == "custom/market.csv"


def test_settings_reject_unsupported_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("APP_ENV", "staging")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)
