"""Provider contract and ingestion result types."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

import pandas as pd


class IngestionError(Exception):
    """Raised when a source cannot be read or its records fail basic checks."""


class DataProvider(Protocol):
    """Contract for providers that return source records without transformation."""

    @property
    def source_name(self) -> str:
        """Short identifier for the source used in run metadata."""

    def read_raw_data(self) -> pd.DataFrame:
        """Return source records without normalizing or transforming their values."""


@dataclass(frozen=True)
class IngestionMetadata:
    """Describes the source and size of one ingestion attempt."""

    source_name: str
    ingested_at: datetime
    record_count: int


@dataclass(frozen=True)
class IngestionResult:
    """Raw records and metadata returned after successful ingestion."""

    raw_data: pd.DataFrame
    metadata: IngestionMetadata
