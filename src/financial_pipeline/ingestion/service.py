"""Ingestion orchestration and non-mutating input validation."""

import logging
from datetime import date, datetime, timezone

import numpy as np
import pandas as pd

from financial_pipeline.ingestion.base import (
    DataProvider,
    IngestionError,
    IngestionMetadata,
    IngestionResult,
)
from financial_pipeline.logging_config import configure_logging

logger = logging.getLogger(__name__)

REQUIRED_COLUMNS = ("symbol", "date", "open", "high", "low", "close", "volume")
NUMERIC_COLUMNS = ("open", "high", "low", "close", "volume")


class IngestionService:
    """Read records from a configured provider and validate their basic shape."""

    def __init__(self, provider: DataProvider) -> None:
        self.provider = provider

    def ingest(self) -> IngestionResult:
        """Return untouched source records with metadata after basic validation."""
        configure_logging()
        logger.info("Starting ingestion from %s", self.provider.source_name)

        try:
            raw_data = self.provider.read_raw_data()
        except IngestionError:
            raise
        except Exception as exc:
            logger.exception(
                "Unexpected error from data provider %s",
                self.provider.source_name,
            )
            raise IngestionError(
                f"Unexpected error from data provider: {self.provider.source_name}"
            ) from exc

        try:
            self._validate_raw_data(raw_data)
        except IngestionError as exc:
            logger.warning(
                "Ingestion validation failed for %s: %s",
                self.provider.source_name,
                exc,
            )
            raise

        metadata = IngestionMetadata(
            source_name=self.provider.source_name,
            ingested_at=datetime.now(timezone.utc),
            record_count=len(raw_data),
        )
        logger.info(
            "Completed ingestion from %s with %d records",
            metadata.source_name,
            metadata.record_count,
        )
        return IngestionResult(raw_data=raw_data, metadata=metadata)

    @staticmethod
    def _validate_raw_data(raw_data: pd.DataFrame) -> None:
        if not isinstance(raw_data, pd.DataFrame):
            raise IngestionError("Data provider must return a pandas DataFrame.")
        if raw_data.empty:
            raise IngestionError("Data provider returned no data rows.")
        if not raw_data.columns.is_unique:
            raise IngestionError("Data provider returned duplicate column names.")

        missing_columns = [
            column for column in REQUIRED_COLUMNS if column not in raw_data.columns
        ]
        if missing_columns:
            raise IngestionError(
                f"Data is missing required columns: {', '.join(missing_columns)}"
            )

        symbols = raw_data["symbol"]
        if symbols.isna().any() or symbols.astype("string").str.strip().eq("").any():
            raise IngestionError("Column 'symbol' contains an empty value.")

        if not IngestionService._has_valid_dates(raw_data["date"]):
            raise IngestionError("Column 'date' contains an invalid date value.")

        for column in NUMERIC_COLUMNS:
            values = pd.to_numeric(raw_data[column], errors="coerce").to_numpy(
                dtype=np.float64,
                na_value=np.nan,
            )
            if not np.isfinite(values).all():
                raise IngestionError(
                    f"Column '{column}' contains a missing or non-numeric value."
                )
            if column == "volume" and not np.equal(values, np.floor(values)).all():
                raise IngestionError("Column 'volume' must contain whole numbers.")

    @staticmethod
    def _has_valid_dates(values: pd.Series) -> bool:
        supported_types = (str, date, datetime, pd.Timestamp)
        if not values.map(lambda value: isinstance(value, supported_types)).all():
            return False
        parsed_dates = pd.to_datetime(values, format="mixed", errors="coerce", utc=True)
        return bool(parsed_dates.notna().all())
