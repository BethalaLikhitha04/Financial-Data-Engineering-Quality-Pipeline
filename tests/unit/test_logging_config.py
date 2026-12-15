import logging
from unittest.mock import patch

from financial_pipeline.config import Settings
from financial_pipeline.logging_config import (
    DATE_FORMAT,
    LOG_FORMAT,
    configure_logging,
)


def test_configure_logging_uses_configured_level_and_format() -> None:
    settings = Settings(log_level="DEBUG")

    with patch("financial_pipeline.logging_config.logging.basicConfig") as basic_config:
        configure_logging(settings)

    basic_config.assert_called_once_with(
        level=logging.DEBUG,
        format=LOG_FORMAT,
        datefmt=DATE_FORMAT,
    )
