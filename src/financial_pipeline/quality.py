"""Financial data validation and structured quality-report generation."""

import logging
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

import numpy as np
import pandas as pd

from financial_pipeline.transformation import (
    MARKET_DATA_COLUMNS,
    TransformationResult,
)

logger = logging.getLogger(__name__)

TICKER_PATTERN = re.compile(r"^[A-Z][A-Z0-9.-]{0,9}$")
REJECTED_COLUMNS = ("source_row", "raw_record", "reasons")


@dataclass(frozen=True)
class QualityReport:
    """Counts, findings, and timestamps for one validation pass."""

    started_at: datetime
    completed_at: datetime
    total_records: int
    valid_records: int
    rejected_records: int
    duplicate_count: int
    failures_by_reason: dict[str, int]

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-friendly representation of this report."""
        return {
            "started_at": self.started_at.isoformat(),
            "completed_at": self.completed_at.isoformat(),
            "total_records": self.total_records,
            "valid_records": self.valid_records,
            "rejected_records": self.rejected_records,
            "duplicate_count": self.duplicate_count,
            "failures_by_reason": dict(self.failures_by_reason),
        }


@dataclass(frozen=True)
class ValidationResult:
    """Valid market-data candidates, rejected source records, and their report."""

    valid_records: pd.DataFrame
    rejected_records: pd.DataFrame
    report: QualityReport


class DataQualityValidator:
    """Apply financial consistency rules to transformed OHLCV records."""

    def validate(
        self,
        transformed: TransformationResult,
        started_at: datetime | None = None,
    ) -> ValidationResult:
        """Separate valid rows from rejected rows and summarize all findings.

        For duplicate ticker/date keys, the first row that passes all other
        quality checks is retained; later rows for that key are rejected.
        """
        validation_started_at = started_at or datetime.now(timezone.utc)
        valid_rows: list[dict[str, Any]] = []
        rejected_rows = [
            {
                "source_row": int(row.source_row),
                "raw_record": row.raw_record,
                "reasons": list(row.reasons),
            }
            for row in transformed.rejected_records.itertuples(index=False)
        ]
        failures_by_reason: dict[str, int] = {}
        duplicate_count = 0
        seen_keys: set[tuple[str, Any]] = set()

        for rejected in rejected_rows:
            for reason in rejected["reasons"]:
                failures_by_reason[reason] = failures_by_reason.get(reason, 0) + 1

        for record in transformed.cleaned_records.to_dict(orient="records"):
            source_row = int(record["source_row"])
            reasons = self._validate_record(record)
            if not reasons:
                key = (record["symbol"], record["date"])
                if key in seen_keys:
                    reasons.append("duplicate_ticker_date")
                    duplicate_count += 1
                else:
                    seen_keys.add(key)

            if reasons:
                rejected_rows.append(
                    {
                        "source_row": source_row,
                        "raw_record": transformed.raw_data.iloc[
                            source_row - 1
                        ].to_dict(),
                        "reasons": reasons,
                    }
                )
                for reason in reasons:
                    failures_by_reason[reason] = failures_by_reason.get(reason, 0) + 1
            else:
                valid_rows.append(record)

        completed_at = datetime.now(timezone.utc)
        total_records = (
            len(transformed.cleaned_records) + len(transformed.rejected_records)
        )
        report = QualityReport(
            started_at=validation_started_at,
            completed_at=completed_at,
            total_records=total_records,
            valid_records=len(valid_rows),
            rejected_records=len(rejected_rows),
            duplicate_count=duplicate_count,
            failures_by_reason=failures_by_reason,
        )
        logger.info(
            "Quality validation processed %d records: %d valid, %d rejected",
            report.total_records,
            report.valid_records,
            report.rejected_records,
        )
        return ValidationResult(
            valid_records=pd.DataFrame(
                valid_rows,
                columns=(*MARKET_DATA_COLUMNS, "source_row"),
            ),
            rejected_records=pd.DataFrame(rejected_rows, columns=REJECTED_COLUMNS),
            report=report,
        )

    @staticmethod
    def _validate_record(record: dict[str, Any]) -> list[str]:
        reasons: list[str] = []
        for column in MARKET_DATA_COLUMNS:
            value = record.get(column)
            if pd.isna(value):
                reasons.append(f"missing_{column}")

        if reasons:
            return reasons

        symbol = record["symbol"]
        if not isinstance(symbol, str) or not TICKER_PATTERN.fullmatch(symbol):
            reasons.append("invalid_symbol")

        trade_date = record["date"]
        if not isinstance(trade_date, (date, datetime, pd.Timestamp)):
            reasons.append("invalid_date")

        prices: dict[str, float] = {}
        for column in ("open", "high", "low", "close"):
            try:
                price = float(record[column])
            except (TypeError, ValueError, OverflowError):
                reasons.append(f"invalid_{column}")
                continue
            if not np.isfinite(price):
                reasons.append(f"invalid_{column}")
                continue
            if price <= 0:
                reasons.append("non_positive_price")
            prices[column] = price

        try:
            volume = float(record["volume"])
        except (TypeError, ValueError, OverflowError):
            reasons.append("invalid_volume")
        else:
            if not np.isfinite(volume) or not volume.is_integer():
                reasons.append("invalid_volume")
            elif volume < 0:
                reasons.append("negative_volume")

        if len(prices) == 4:
            if prices["high"] < prices["low"]:
                reasons.append("high_below_low")
            if not prices["low"] <= prices["open"] <= prices["high"]:
                reasons.append("open_outside_range")
            if not prices["low"] <= prices["close"] <= prices["high"]:
                reasons.append("close_outside_range")

        return list(dict.fromkeys(reasons))
