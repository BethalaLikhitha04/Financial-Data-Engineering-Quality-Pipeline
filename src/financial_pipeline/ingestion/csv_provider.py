"""CSV implementation of the financial-data provider interface."""

import csv
import logging
from pathlib import Path

import pandas as pd

from financial_pipeline.config import Settings, get_settings
from financial_pipeline.ingestion.base import IngestionError

logger = logging.getLogger(__name__)


class CsvDataProvider:
    """Read CSV records as strings while preserving source field values."""

    source_name = "csv"

    def __init__(
        self,
        path: str | Path | None = None,
        settings: Settings | None = None,
    ) -> None:
        resolved_settings = settings or get_settings()
        self.path = (
            Path(path) if path is not None else resolved_settings.csv_source_path
        )

    def read_raw_data(self) -> pd.DataFrame:
        """Read a CSV after checking that its structure is well-formed."""
        try:
            if not self.path.exists():
                raise IngestionError(f"CSV file does not exist: {self.path}")
            if not self.path.is_file():
                raise IngestionError(f"CSV path is not a file: {self.path}")

            with self.path.open("r", encoding="utf-8-sig", newline="") as csv_file:
                reader = csv.reader(csv_file, strict=True)
                try:
                    headers = next(reader)
                except StopIteration as exc:
                    raise IngestionError(f"CSV file is empty: {self.path}") from exc

                if not headers or any(not header.strip() for header in headers):
                    raise IngestionError(f"CSV header is empty or invalid: {self.path}")
                if len(headers) != len(set(headers)):
                    raise IngestionError(
                        f"CSV contains duplicate column names: {self.path}"
                    )

                record_count = 0
                for row_number, row in enumerate(reader, start=2):
                    if not row:
                        continue
                    if len(row) != len(headers):
                        raise IngestionError(
                            f"CSV row {row_number} has {len(row)} fields; "
                            f"expected {len(headers)}: {self.path}"
                        )
                    record_count += 1

            if record_count == 0:
                raise IngestionError(f"CSV file contains no data rows: {self.path}")

            return pd.read_csv(
                self.path,
                dtype=str,
                keep_default_na=False,
                encoding="utf-8-sig",
                on_bad_lines="error",
            )
        except IngestionError:
            logger.warning("CSV ingestion rejected source %s", self.path)
            raise
        except Exception as exc:
            logger.exception("Unexpected error while reading CSV source %s", self.path)
            raise IngestionError(
                f"Unable to read CSV source: {self.path}"
            ) from exc
