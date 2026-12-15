from copy import deepcopy

import pandas as pd
import pytest

from financial_pipeline.transformation import (
    TransformationError,
    transform_market_data,
)


def test_transform_normalizes_columns_types_and_dates() -> None:
    raw_data = pd.DataFrame(
        [
            {
                " Ticker ": " aapl ",
                "Trade Date": "2024-01-02",
                "Open": "187.15",
                "High": "188.44",
                "Low": "183.89",
                "Close": "185.64",
                "Volume": "82488700",
                "Vendor Note": "keep source separately",
            }
        ]
    )

    result = transform_market_data(raw_data)

    assert result.cleaned_records.loc[0, "symbol"] == "AAPL"
    assert result.cleaned_records.loc[0, "date"] == pd.Timestamp("2024-01-02").date()
    assert result.cleaned_records.loc[0, "open"] == 187.15
    assert result.cleaned_records.loc[0, "volume"] == 82488700
    assert result.cleaned_records.loc[0, "source_row"] == 1
    assert result.rejected_records.empty
    assert "Vendor Note" in result.raw_data.columns


def test_transform_preserves_raw_data_and_separates_missing_values() -> None:
    raw_data = pd.DataFrame(
        [
            {
                "symbol": "AAPL",
                "date": "2024-01-02",
                "open": "",
                "high": "188.44",
                "low": "183.89",
                "close": "185.64",
                "volume": "82488700",
            },
            {
                "symbol": "MSFT",
                "date": "2024-01-02",
                "open": "373.86",
                "high": "375.90",
                "low": "366.77",
                "close": "370.87",
                "volume": "25258600",
            },
        ]
    )
    original = deepcopy(raw_data)

    result = transform_market_data(raw_data)

    pd.testing.assert_frame_equal(result.raw_data, original)
    pd.testing.assert_frame_equal(raw_data, original)
    assert len(result.cleaned_records) == 1
    assert len(result.rejected_records) == 1
    assert result.rejected_records.loc[0, "reasons"] == ("missing_open",)
    assert result.rejected_records.loc[0, "raw_record"]["open"] == ""


@pytest.mark.parametrize(
    ("field", "value", "expected_reason"),
    [
        ("date", "not-a-date", "invalid_date"),
        ("close", "not-a-number", "invalid_close"),
        ("volume", "2.5", "invalid_volume"),
    ],
)
def test_transform_separates_malformed_dates_and_types(
    field: str,
    value: str,
    expected_reason: str,
) -> None:
    row = {
        "symbol": "AAPL",
        "date": "2024-01-02",
        "open": "187.15",
        "high": "188.44",
        "low": "183.89",
        "close": "185.64",
        "volume": "82488700",
    }
    row[field] = value

    result = transform_market_data(pd.DataFrame([row]))

    assert result.cleaned_records.empty
    assert expected_reason in result.rejected_records.loc[0, "reasons"]


def test_transform_keeps_duplicate_records_for_quality_validation() -> None:
    row = {
        "symbol": "AAPL",
        "date": "2024-01-02",
        "open": "187.15",
        "high": "188.44",
        "low": "183.89",
        "close": "185.64",
        "volume": "82488700",
    }

    result = transform_market_data(pd.DataFrame([row, row]))

    assert len(result.cleaned_records) == 2
    assert result.cleaned_records["symbol"].tolist() == ["AAPL", "AAPL"]


def test_transform_rejects_missing_required_columns() -> None:
    with pytest.raises(TransformationError, match="volume"):
        transform_market_data(
            pd.DataFrame(
                [
                    {
                        "symbol": "AAPL",
                        "date": "2024-01-02",
                        "open": "187.15",
                    }
                ]
            )
        )


def test_transform_rejects_colliding_normalized_column_names() -> None:
    raw_data = pd.DataFrame(
        [["AAPL", "AAPL", "2024-01-02", "1", "2", "0", "1", "1"]],
        columns=[
            "symbol",
            " SYMBOL ",
            "date",
            "open",
            "high",
            "low",
            "close",
            "volume",
        ],
    )

    with pytest.raises(TransformationError, match="duplicate names"):
        transform_market_data(raw_data)
