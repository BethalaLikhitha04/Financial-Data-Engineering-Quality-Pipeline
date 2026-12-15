"""Normalize source records into typed OHLCV candidates without losing raw input."""

import re
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd


MARKET_DATA_COLUMNS = ("symbol", "date", "open", "high", "low", "close", "volume")
PRICE_COLUMNS = ("open", "high", "low", "close")
NUMERIC_COLUMNS = (*PRICE_COLUMNS, "volume")
REJECTED_COLUMNS = ("source_row", "raw_record", "reasons")

COLUMN_ALIASES = {
    "ticker": "symbol",
    "trade_date": "date",
    "trading_date": "date",
}


class TransformationError(ValueError):
    """Raised when source columns cannot be mapped to the market-data schema."""


@dataclass(frozen=True)
class TransformationResult:
    """Typed candidates, row-level transformation rejections, and original input."""

    raw_data: pd.DataFrame
    cleaned_records: pd.DataFrame
    rejected_records: pd.DataFrame


def transform_market_data(raw_data: pd.DataFrame) -> TransformationResult:
    """Normalize columns/types and separate unparseable rows from candidates.

    Duplicate ticker/date rows are intentionally retained here. The quality
    validator applies a deterministic first-valid-record-wins policy later.
    """
    if not isinstance(raw_data, pd.DataFrame):
        raise TransformationError("Raw market data must be a pandas DataFrame.")

    normalized_columns = [_normalize_column_name(column) for column in raw_data.columns]
    if len(normalized_columns) != len(set(normalized_columns)):
        raise TransformationError("Column normalization produced duplicate names.")

    records = raw_data.copy(deep=True)
    records.columns = normalized_columns

    missing_columns = [
        column for column in MARKET_DATA_COLUMNS if column not in records.columns
    ]
    if missing_columns:
        raise TransformationError(
            f"Missing required market-data columns: {', '.join(missing_columns)}"
        )

    cleaned_rows: list[dict[str, Any]] = []
    rejected_rows: list[dict[str, Any]] = []

    for position in range(len(records)):
        row = records.iloc[position]
        raw_record = raw_data.iloc[position].to_dict()
        reasons: list[str] = []
        cleaned_row: dict[str, Any] = {"source_row": position + 1}

        symbol = row["symbol"]
        if _is_missing(symbol):
            reasons.append("missing_symbol")
        else:
            cleaned_row["symbol"] = str(symbol).strip().upper()

        trade_date = row["date"]
        if _is_missing(trade_date):
            reasons.append("missing_date")
        else:
            try:
                parsed_date = pd.to_datetime(
                    trade_date,
                    format="mixed",
                    errors="coerce",
                    utc=True,
                )
            except (TypeError, ValueError, OverflowError):
                parsed_date = pd.NaT
            if pd.isna(parsed_date):
                reasons.append("invalid_date")
            else:
                cleaned_row["date"] = parsed_date.date()

        for column in NUMERIC_COLUMNS:
            value = row[column]
            if _is_missing(value):
                reasons.append(f"missing_{column}")
                continue

            try:
                numeric_value = pd.to_numeric(value, errors="coerce")
                numeric_float = float(numeric_value)
            except (TypeError, ValueError, OverflowError):
                reasons.append(f"invalid_{column}")
                continue
            if pd.isna(numeric_value) or not np.isfinite(numeric_float):
                reasons.append(f"invalid_{column}")
                continue

            if column == "volume":
                if not numeric_float.is_integer():
                    reasons.append("invalid_volume")
                    continue
                cleaned_row[column] = int(numeric_float)
            else:
                cleaned_row[column] = numeric_float

        if reasons:
            rejected_rows.append(
                {
                    "source_row": position + 1,
                    "raw_record": raw_record,
                    "reasons": tuple(reasons),
                }
            )
        else:
            cleaned_rows.append(cleaned_row)

    cleaned_columns = (*MARKET_DATA_COLUMNS, "source_row")
    cleaned_records = pd.DataFrame(cleaned_rows, columns=cleaned_columns)
    rejected_records = pd.DataFrame(rejected_rows, columns=REJECTED_COLUMNS)
    return TransformationResult(
        raw_data=raw_data,
        cleaned_records=cleaned_records,
        rejected_records=rejected_records,
    )


def _normalize_column_name(column: object) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "_", str(column).strip().lower()).strip("_")
    return COLUMN_ALIASES.get(normalized, normalized)


def _is_missing(value: object) -> bool:
    missing_value = pd.isna(value)
    if isinstance(missing_value, (bool, np.bool_)) and missing_value:
        return True
    return isinstance(value, str) and not value.strip()
