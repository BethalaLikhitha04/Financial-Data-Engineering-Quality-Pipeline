"""Application logging configuration."""

import logging

from financial_pipeline.config import Settings, get_settings

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
DATE_FORMAT = "%Y-%m-%dT%H:%M:%S%z"


def configure_logging(settings: Settings | None = None) -> None:
    """Configure standard-library logging using the application settings."""
    resolved_settings = settings or get_settings()
    level = getattr(logging, resolved_settings.log_level, None)
    if not isinstance(level, int):
        raise ValueError(f"Unsupported log level: {resolved_settings.log_level}")

    logging.basicConfig(
        level=level,
        format=LOG_FORMAT,
        datefmt=DATE_FORMAT,
    )
