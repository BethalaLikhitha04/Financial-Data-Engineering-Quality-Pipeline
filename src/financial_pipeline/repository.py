"""Transactional persistence and query operations for pipeline records."""

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from financial_pipeline.models import (
    IngestionRun,
    MarketDataRecord,
    QualityReportRecord,
    RejectedRecord,
)
from financial_pipeline.quality import QualityReport


class FinancialDataRepository:
    """Database operations that participate in the caller's transaction."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def add_run(self, run: IngestionRun) -> None:
        self.session.add(run)

    def mark_run_failed(
        self,
        run_id: str,
        completed_at: datetime,
        error_message: str,
    ) -> None:
        run = self.session.get(IngestionRun, run_id)
        if run is None:
            raise LookupError(f"Pipeline run not found: {run_id}")
        run.status = "failed"
        run.completed_at = completed_at
        run.error_message = error_message

    def mark_run_completed(
        self,
        run_id: str,
        completed_at: datetime,
        report: QualityReport,
    ) -> None:
        run = self.session.get(IngestionRun, run_id)
        if run is None:
            raise LookupError(f"Pipeline run not found: {run_id}")
        run.status = (
            "completed_with_rejections"
            if report.rejected_records
            else "completed"
        )
        run.completed_at = completed_at
        run.total_records = report.total_records
        run.valid_records = report.valid_records
        run.rejected_records = report.rejected_records
        run.error_message = None

    def upsert_market_data(self, records: list[dict[str, Any]]) -> int:
        """Insert or update market rows using their unique symbol/date key."""
        if not records:
            return 0

        values = [_market_data_values(record) for record in records]
        dialect_name = self.session.get_bind().dialect.name
        if dialect_name == "postgresql":
            statement = postgresql_insert(MarketDataRecord).values(values)
        elif dialect_name == "sqlite":
            statement = sqlite_insert(MarketDataRecord).values(values)
        else:
            self._upsert_with_select(values)
            return len(values)

        excluded = statement.excluded
        statement = statement.on_conflict_do_update(
            index_elements=["symbol", "trade_date"],
            set_={
                "open": excluded.open,
                "high": excluded.high,
                "low": excluded.low,
                "close": excluded.close,
                "volume": excluded.volume,
                "updated_at": excluded.updated_at,
            },
        )
        self.session.execute(statement)
        return len(values)

    def save_quality_report(
        self,
        run_id: str,
        report: QualityReport,
        rejected_records: list[dict[str, Any]],
    ) -> None:
        quality_record = QualityReportRecord(
            run_id=run_id,
            started_at=report.started_at,
            completed_at=report.completed_at,
            total_records=report.total_records,
            valid_records=report.valid_records,
            rejected_records=report.rejected_records,
            duplicate_count=report.duplicate_count,
            failures_by_reason=report.failures_by_reason,
        )
        self.session.add(quality_record)
        self.session.add_all(
            [
                RejectedRecord(
                    run_id=run_id,
                    source_row=int(record["source_row"]),
                    raw_record=_json_safe(record["raw_record"]),
                    reasons=list(record["reasons"]),
                )
                for record in rejected_records
            ]
        )

    def get_run(self, run_id: str) -> IngestionRun | None:
        return self.session.get(IngestionRun, run_id)

    def get_latest_run(self) -> IngestionRun | None:
        statement = (
            select(IngestionRun)
            .order_by(IngestionRun.started_at.desc())
            .limit(1)
        )
        return self.session.scalar(statement)

    def get_quality_report(
        self,
        run_id: str | None = None,
    ) -> QualityReportRecord | None:
        statement: Select[tuple[QualityReportRecord]] = select(QualityReportRecord)
        if run_id is not None:
            statement = statement.where(QualityReportRecord.run_id == run_id)
        statement = (
            statement.order_by(QualityReportRecord.completed_at.desc())
            .limit(1)
        )
        return self.session.scalar(statement)

    def list_rejected_records(self, run_id: str) -> list[RejectedRecord]:
        statement = (
            select(RejectedRecord)
            .where(RejectedRecord.run_id == run_id)
            .order_by(RejectedRecord.source_row)
        )
        return list(self.session.scalars(statement))

    def list_market_data(
        self,
        symbol: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[MarketDataRecord]:
        statement = select(MarketDataRecord)
        if symbol:
            statement = statement.where(MarketDataRecord.symbol == symbol.upper())
        statement = (
            statement.order_by(
                MarketDataRecord.trade_date.desc(),
                MarketDataRecord.symbol,
            )
            .limit(limit)
            .offset(offset)
        )
        return list(self.session.scalars(statement))

    def _upsert_with_select(self, values: list[dict[str, Any]]) -> None:
        for value in values:
            statement = select(MarketDataRecord).where(
                MarketDataRecord.symbol == value["symbol"],
                MarketDataRecord.trade_date == value["trade_date"],
            )
            existing = self.session.scalar(statement)
            if existing is None:
                self.session.add(MarketDataRecord(**value))
            else:
                for key, field_value in value.items():
                    if key not in {"symbol", "trade_date"}:
                        setattr(existing, key, field_value)


def _market_data_values(record: dict[str, Any]) -> dict[str, Any]:
    trade_date = record["date"]
    if isinstance(trade_date, datetime):
        trade_date = trade_date.date()
    if not isinstance(trade_date, date):
        raise ValueError("Market-data date must be a date or datetime value.")

    return {
        "symbol": str(record["symbol"]).upper(),
        "trade_date": trade_date,
        "open": Decimal(str(record["open"])),
        "high": Decimal(str(record["high"])),
        "low": Decimal(str(record["low"])),
        "close": Decimal(str(record["close"])),
        "volume": int(record["volume"]),
        "updated_at": datetime.now(timezone.utc),
    }


def _json_safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if hasattr(value, "item"):
        return _json_safe(value.item())
    return value
