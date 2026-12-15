from datetime import datetime, timezone

import pandas as pd
import pytest

from financial_pipeline.quality import DataQualityValidator
from financial_pipeline.transformation import transform_market_data

VALID_ROW = {
    "symbol": "AAPL",
    "date": "2024-01-02",
    "open": "187.15",
    "high": "188.44",
    "low": "183.89",
    "close": "185.64",
    "volume": "82488700",
}


def _validate(rows: list[dict[str, str]]):
    transformed = transform_market_data(pd.DataFrame(rows))
    return DataQualityValidator().validate(transformed)


def test_quality_report_counts_valid_records_and_timestamps() -> None:
    result = _validate([VALID_ROW])

    assert len(result.valid_records) == 1
    assert result.rejected_records.empty
    assert result.report.total_records == 1
    assert result.report.valid_records == 1
    assert result.report.rejected_records == 0
    assert result.report.started_at.tzinfo == timezone.utc
    assert result.report.completed_at >= result.report.started_at


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("open", "-1", "non_positive_price"),
        ("low", "0", "non_positive_price"),
        ("volume", "-1", "negative_volume"),
        ("symbol", "bad ticker!", "invalid_symbol"),
        ("high", "180", "high_below_low"),
        ("open", "200", "open_outside_range"),
        ("close", "200", "close_outside_range"),
    ],
)
def test_financial_rules_reject_invalid_records(
    field: str,
    value: str,
    reason: str,
) -> None:
    row = {**VALID_ROW, field: value}

    result = _validate([row])

    assert result.valid_records.empty
    assert reason in result.rejected_records.loc[0, "reasons"]
    assert result.rejected_records.loc[0, "raw_record"][field] == value


def test_duplicate_ticker_date_keeps_first_valid_row_and_reports_duplicate() -> None:
    result = _validate([VALID_ROW, {**VALID_ROW, "close": "186.00"}])

    assert len(result.valid_records) == 1
    assert result.valid_records.loc[0, "close"] == 185.64
    assert len(result.rejected_records) == 1
    assert result.rejected_records.loc[0, "reasons"] == ["duplicate_ticker_date"]
    assert result.report.duplicate_count == 1
    assert result.report.failures_by_reason == {"duplicate_ticker_date": 1}


def test_invalid_first_duplicate_does_not_shadow_later_valid_record() -> None:
    invalid_first = {**VALID_ROW, "high": "180"}

    result = _validate([invalid_first, VALID_ROW])

    assert len(result.valid_records) == 1
    assert result.valid_records.loc[0, "source_row"] == 2
    assert result.report.duplicate_count == 0


def test_transformation_rejections_are_included_in_quality_report() -> None:
    result = _validate([{**VALID_ROW, "open": "not-a-number"}])

    assert result.report.total_records == 1
    assert result.report.valid_records == 0
    assert result.report.rejected_records == 1
    assert result.report.failures_by_reason == {"invalid_open": 1}
    assert result.rejected_records.loc[0, "raw_record"]["open"] == "not-a-number"


def test_quality_validator_accepts_explicit_start_timestamp() -> None:
    started_at = datetime(2024, 1, 1, tzinfo=timezone.utc)
    transformed = transform_market_data(pd.DataFrame([VALID_ROW]))

    report = DataQualityValidator().validate(transformed, started_at).report

    assert report.started_at == started_at
