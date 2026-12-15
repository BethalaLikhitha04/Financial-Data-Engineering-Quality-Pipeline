from pathlib import Path

import pandas as pd


def test_sample_market_data_has_expected_columns_and_valid_ohlc_values() -> None:
    sample_path = (
        Path(__file__).resolve().parents[2] / "data" / "sample" / "market_data.csv"
    )
    data = pd.read_csv(sample_path)

    assert list(data.columns) == [
        "symbol",
        "date",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ]
    assert len(data) >= 1
    required_columns = ["symbol", "date", "open", "high", "low", "close", "volume"]
    assert data[required_columns].notna().all().all()
    assert (data[["open", "high", "low", "close"]] > 0).all().all()
    assert (data["volume"] >= 0).all()
    assert (data["high"] >= data[["open", "low", "close"]].max(axis=1)).all()
    assert (data["low"] <= data[["open", "high", "close"]].min(axis=1)).all()
