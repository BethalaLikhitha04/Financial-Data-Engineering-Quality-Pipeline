from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from financial_pipeline.database import (
    DatabaseConfigurationError,
    create_database_engine,
)
from financial_pipeline.models import (
    IngestionRun,
    MarketDataRecord,
    QualityReportRecord,
    RejectedRecord,
)
from financial_pipeline.quality import QualityReport
from financial_pipeline.repository import FinancialDataRepository

RUN_ID = "0b4b12ae-388d-4c36-a93d-7a8a1be503ba"
VALID_RECORD = {
    "symbol": "AAPL",
    "date": date(2024, 1, 2),
    "open": 187.15,
    "high": 188.44,
    "low": 183.89,
    "close": 185.64,
    "volume": 82488700,
}


def _insert_run(session_factory: sessionmaker) -> None:
    with session_factory() as session, session.begin():
        FinancialDataRepository(session).add_run(
            IngestionRun(
                run_id=RUN_ID,
                source_name="csv",
                status="running",
                started_at=datetime.now(timezone.utc),
            )
        )


def test_database_url_is_required() -> None:
    with pytest.raises(DatabaseConfigurationError, match="DATABASE_URL"):
        create_database_engine("")


def test_market_data_upsert_is_idempotent_and_updates_existing_values(
    session_factory: sessionmaker,
) -> None:
    with session_factory() as session, session.begin():
        repo = FinancialDataRepository(session)
        assert repo.upsert_market_data([VALID_RECORD]) == 1

    updated = {**VALID_RECORD, "close": 186.0, "volume": 900}
    with session_factory() as session, session.begin():
        repo = FinancialDataRepository(session)
        assert repo.upsert_market_data([updated]) == 1

    with session_factory() as session:
        rows = list(session.scalars(select(MarketDataRecord)))

    assert len(rows) == 1
    assert rows[0].close == Decimal("186.00000000")
    assert rows[0].volume == 900


def test_market_data_transaction_rolls_back_after_failure(
    session_factory: sessionmaker,
) -> None:
    with pytest.raises(RuntimeError, match="force rollback"):
        with session_factory() as session, session.begin():
            FinancialDataRepository(session).upsert_market_data([VALID_RECORD])
            raise RuntimeError("force rollback")

    with session_factory() as session:
        count = session.scalar(select(func.count()).select_from(MarketDataRecord))

    assert count == 0


def test_quality_report_and_rejected_records_are_saved_together(
    session_factory: sessionmaker,
) -> None:
    _insert_run(session_factory)
    now = datetime.now(timezone.utc)
    report = QualityReport(
        started_at=now,
        completed_at=now,
        total_records=1,
        valid_records=0,
        rejected_records=1,
        duplicate_count=0,
        failures_by_reason={"invalid_date": 1},
    )

    with session_factory() as session, session.begin():
        FinancialDataRepository(session).save_quality_report(
            RUN_ID,
            report,
            [
                {
                    "source_row": 1,
                    "raw_record": {"date": "not-a-date"},
                    "reasons": ["invalid_date"],
                }
            ],
        )

    with session_factory() as session:
        persisted_report = session.scalar(select(QualityReportRecord))
        rejected = session.scalar(select(RejectedRecord))

    assert persisted_report is not None
    assert persisted_report.failures_by_reason == {"invalid_date": 1}
    assert rejected is not None
    assert rejected.raw_record == {"date": "not-a-date"}
    assert rejected.reasons == ["invalid_date"]
