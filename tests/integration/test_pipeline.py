from datetime import timezone

import pandas as pd
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import sessionmaker

from financial_pipeline.ingestion import CsvDataProvider, IngestionError
from financial_pipeline.models import (
    IngestionRun,
    MarketDataRecord,
    QualityReportRecord,
    RejectedRecord,
)
from financial_pipeline.pipeline import (
    FinancialDataPipeline,
    PipelineExecutionError,
)
from financial_pipeline.repository import FinancialDataRepository


class FrameProvider:
    source_name = "synthetic-test"

    def __init__(self, data: pd.DataFrame) -> None:
        self.data = data

    def read_raw_data(self) -> pd.DataFrame:
        return self.data.copy(deep=True)


class BrokenProvider:
    source_name = "broken-test"

    def read_raw_data(self) -> pd.DataFrame:
        raise IngestionError("Input file is missing.")


def _count(session_factory: sessionmaker, model: type) -> int:
    with session_factory() as session:
        return int(session.scalar(select(func.count()).select_from(model)) or 0)


def test_pipeline_runs_all_stages_and_persists_results(
    session_factory: sessionmaker,
) -> None:
    pipeline = FinancialDataPipeline(
        CsvDataProvider(path="data/sample/market_data.csv"),
        session_factory,
    )

    result = pipeline.run()

    assert result.status == "completed"
    assert result.report.total_records == 6
    assert result.report.valid_records == 6
    assert _count(session_factory, MarketDataRecord) == 6
    assert _count(session_factory, QualityReportRecord) == 1
    with session_factory() as session:
        run = session.get(IngestionRun, result.run_id)
    assert run is not None
    assert run.status == "completed"
    assert run.error_message is None


def test_repeated_pipeline_runs_upsert_instead_of_duplicate_market_rows(
    session_factory: sessionmaker,
) -> None:
    pipeline = FinancialDataPipeline(
        CsvDataProvider(path="data/sample/market_data.csv"),
        session_factory,
    )

    first = pipeline.run()
    second = pipeline.run()

    assert first.run_id != second.run_id
    assert _count(session_factory, MarketDataRecord) == 6
    assert _count(session_factory, IngestionRun) == 2
    assert _count(session_factory, QualityReportRecord) == 2


def test_pipeline_completes_with_rejections_and_persists_explanations(
    session_factory: sessionmaker,
) -> None:
    data = pd.DataFrame(
        [
            {
                "symbol": "AAPL",
                "date": "2024-01-02",
                "open": "187.15",
                "high": "188.44",
                "low": "183.89",
                "close": "185.64",
                "volume": "82488700",
            },
            {
                "symbol": "BAD SYMBOL",
                "date": "2024-01-03",
                "open": "184.22",
                "high": "185.88",
                "low": "183.43",
                "close": "184.25",
                "volume": "58414500",
            },
        ]
    )

    result = FinancialDataPipeline(
        FrameProvider(data),
        session_factory,
    ).run()

    assert result.status == "completed_with_rejections"
    assert result.report.valid_records == 1
    assert result.report.rejected_records == 1
    assert _count(session_factory, MarketDataRecord) == 1
    assert _count(session_factory, RejectedRecord) == 1
    with session_factory() as session:
        rejected = session.scalar(select(RejectedRecord))
    assert rejected is not None
    assert rejected.reasons == ["invalid_symbol"]


def test_pipeline_failure_is_recorded_without_success_report(
    session_factory: sessionmaker,
) -> None:
    with pytest.raises(PipelineExecutionError) as error:
        FinancialDataPipeline(BrokenProvider(), session_factory).run()

    failure = error.value
    assert failure.stage == "ingestion"
    assert failure.status_recorded
    assert _count(session_factory, MarketDataRecord) == 0
    assert _count(session_factory, QualityReportRecord) == 0
    with session_factory() as session:
        run = session.get(IngestionRun, failure.run_id)
    assert run is not None
    assert run.status == "failed"
    assert run.error_message == "ingestion: IngestionError"


def test_database_failure_rolls_back_results_then_marks_run_failed(
    session_factory: sessionmaker,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_upsert(self, records):
        raise RuntimeError("forced database failure")

    monkeypatch.setattr(FinancialDataRepository, "upsert_market_data", fail_upsert)
    with pytest.raises(PipelineExecutionError) as error:
        FinancialDataPipeline(
            CsvDataProvider(path="data/sample/market_data.csv"),
            session_factory,
        ).run()

    failure = error.value
    assert failure.stage == "persistence"
    assert failure.status_recorded
    assert _count(session_factory, MarketDataRecord) == 0
    assert _count(session_factory, QualityReportRecord) == 0
    with session_factory() as session:
        run = session.get(IngestionRun, failure.run_id)
    assert run is not None
    assert run.status == "failed"


def test_pipeline_run_timestamps_are_utc(
    session_factory: sessionmaker,
) -> None:
    result = FinancialDataPipeline(
        CsvDataProvider(path="data/sample/market_data.csv"),
        session_factory,
    ).run()

    assert result.started_at.tzinfo == timezone.utc
    assert result.completed_at >= result.started_at
