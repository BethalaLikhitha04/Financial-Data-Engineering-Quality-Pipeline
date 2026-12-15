from datetime import timezone

import pandas as pd
import pytest

from financial_pipeline.config import Settings
from financial_pipeline.ingestion import (
    CsvDataProvider,
    IngestionError,
    IngestionService,
)

CSV_HEADER = "symbol,date,open,high,low,close,volume"
CSV_ROW = "AAPL,2024-01-02,187.15,188.44,183.89,185.64,82488700"


def _write_csv(tmp_path, contents: str):
    path = tmp_path / "market_data.csv"
    path.write_text(contents, encoding="utf-8")
    return path


def test_ingestion_reads_sample_fixture_and_adds_metadata() -> None:
    provider = CsvDataProvider(path="data/sample/market_data.csv")

    result = IngestionService(provider).ingest()

    assert result.metadata.source_name == "csv"
    assert result.metadata.record_count == 6
    assert result.metadata.ingested_at.tzinfo == timezone.utc
    assert result.raw_data.loc[0, "open"] == "187.15"
    assert isinstance(result.raw_data.loc[0, "open"], str)
    assert "ingested_at" not in result.raw_data.columns


def test_csv_provider_uses_configured_path(tmp_path) -> None:
    path = _write_csv(tmp_path, f"{CSV_HEADER}\n{CSV_ROW}\n")
    settings = Settings(csv_source_path=path)

    result = IngestionService(CsvDataProvider(settings=settings)).ingest()

    assert result.metadata.record_count == 1
    assert result.raw_data.loc[0, "symbol"] == "AAPL"


def test_csv_values_and_additional_columns_are_preserved(tmp_path) -> None:
    path = _write_csv(
        tmp_path,
        f"{CSV_HEADER},vendor_note\n"
        "AAPL,2024-01-02,0187.150,188.44,183.89,185.64,82488700,original text\n",
    )

    raw_data = CsvDataProvider(path=path).read_raw_data()

    assert raw_data.loc[0, "open"] == "0187.150"
    assert raw_data.loc[0, "vendor_note"] == "original text"
    assert all(isinstance(value, str) for value in raw_data.loc[0].tolist())


def test_csv_provider_rejects_missing_file(tmp_path) -> None:
    provider = CsvDataProvider(path=tmp_path / "missing.csv")

    with pytest.raises(IngestionError, match="does not exist"):
        provider.read_raw_data()


@pytest.mark.parametrize(
    "contents",
    [
        "",
        f"{CSV_HEADER}\n",
    ],
)
def test_ingestion_rejects_empty_csv(tmp_path, contents: str) -> None:
    path = _write_csv(tmp_path, contents)

    with pytest.raises(IngestionError, match="empty|no data rows"):
        IngestionService(CsvDataProvider(path=path)).ingest()


def test_csv_provider_rejects_malformed_rows(tmp_path) -> None:
    path = _write_csv(tmp_path, f"{CSV_HEADER}\nAAPL,2024-01-02,187.15\n")

    with pytest.raises(IngestionError, match="expected 7"):
        CsvDataProvider(path=path).read_raw_data()


def test_csv_provider_rejects_duplicate_headers(tmp_path) -> None:
    path = _write_csv(
        tmp_path,
        "symbol,date,open,high,low,close,volume,volume\n"
        "AAPL,2024-01-02,187.15,188.44,183.89,185.64,82488700,82488700\n",
    )

    with pytest.raises(IngestionError, match="duplicate column"):
        CsvDataProvider(path=path).read_raw_data()


def test_ingestion_rejects_missing_required_columns(tmp_path) -> None:
    path = _write_csv(
        tmp_path,
        "symbol,date,open,high,low,close\n"
        "AAPL,2024-01-02,187.15,188.44,183.89,185.64\n",
    )

    with pytest.raises(IngestionError, match="volume"):
        IngestionService(CsvDataProvider(path=path)).ingest()


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("date", "not-a-date"),
        ("open", "not-a-number"),
        ("open", ""),
        ("volume", "1.5"),
        ("close", "inf"),
        ("symbol", ""),
    ],
)
def test_ingestion_rejects_invalid_basic_types(
    tmp_path,
    column: str,
    value: str,
) -> None:
    values = dict(
        zip(
            CSV_HEADER.split(","),
            CSV_ROW.split(","),
            strict=True,
        )
    )
    values[column] = value
    row = ",".join(values[name] for name in CSV_HEADER.split(","))
    path = _write_csv(tmp_path, f"{CSV_HEADER}\n{row}\n")

    with pytest.raises(IngestionError):
        IngestionService(CsvDataProvider(path=path)).ingest()


def test_ingestion_wraps_unexpected_provider_errors() -> None:
    class BrokenProvider:
        source_name = "broken-test-provider"

        def read_raw_data(self) -> pd.DataFrame:
            raise RuntimeError("provider failure")

    with pytest.raises(IngestionError, match="Unexpected error from data provider"):
        IngestionService(BrokenProvider()).ingest()
