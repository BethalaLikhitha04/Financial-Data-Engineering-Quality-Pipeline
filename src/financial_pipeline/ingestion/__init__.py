"""Financial market data ingestion interfaces and adapters."""

from financial_pipeline.ingestion.base import (
    DataProvider,
    IngestionError,
    IngestionMetadata,
    IngestionResult,
)
from financial_pipeline.ingestion.csv_provider import CsvDataProvider
from financial_pipeline.ingestion.service import IngestionService

__all__ = [
    "CsvDataProvider",
    "DataProvider",
    "IngestionError",
    "IngestionMetadata",
    "IngestionResult",
    "IngestionService",
]
