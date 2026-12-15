"""HTTP routes for health, pipeline execution, and persisted data."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from financial_pipeline.api.dependencies import get_session
from financial_pipeline.api.schemas import (
    HealthResponse,
    MarketDataPageResponse,
    MarketDataResponse,
    PipelineRunResponse,
    PipelineStatusResponse,
    QualityReportResponse,
    RejectedRecordResponse,
)
from financial_pipeline.ingestion import CsvDataProvider
from financial_pipeline.models import IngestionRun
from financial_pipeline.pipeline import (
    FinancialDataPipeline,
    PipelineExecutionError,
)
from financial_pipeline.repository import FinancialDataRepository

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/health", response_model=HealthResponse, tags=["health"])
def health(request: Request) -> HealthResponse:
    """Report application and database readiness without exposing credentials."""
    session_factory = request.app.state.session_factory
    if session_factory is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is not configured.",
        )

    try:
        with session_factory() as session:
            session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        logger.exception("Database health check failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is unavailable.",
        ) from exc

    return HealthResponse(status="ok", database="connected")


@router.post(
    "/pipeline/run",
    response_model=PipelineRunResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["pipeline"],
)
def run_pipeline(request: Request) -> PipelineRunResponse:
    """Run the configured CSV pipeline synchronously and return its summary."""
    session_factory = request.app.state.session_factory
    if session_factory is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is not configured.",
        )

    settings = request.app.state.settings
    pipeline = FinancialDataPipeline(
        CsvDataProvider(settings=settings),
        session_factory,
    )
    try:
        result = pipeline.run()
    except PipelineExecutionError as exc:
        error_status = (
            422
            if exc.stage in {"ingestion", "transformation", "validation"}
            else status.HTTP_500_INTERNAL_SERVER_ERROR
        )
        raise HTTPException(
            status_code=error_status,
            detail={
                "message": str(exc),
                "run_id": exc.run_id,
                "stage": exc.stage,
                "status_recorded": exc.status_recorded,
            },
        ) from exc

    report = result.report
    return PipelineRunResponse(
        run_id=result.run_id,
        status=result.status,
        source_name=result.source_name,
        started_at=result.started_at,
        completed_at=result.completed_at,
        total_records=report.total_records,
        valid_records=report.valid_records,
        rejected_records=report.rejected_records,
        duplicate_count=report.duplicate_count,
        failures_by_reason=report.failures_by_reason,
    )


@router.get(
    "/pipeline/status",
    response_model=PipelineStatusResponse,
    tags=["pipeline"],
)
def pipeline_status(
    session: Annotated[Session, Depends(get_session)],
    run_id: str | None = Query(default=None),
) -> PipelineStatusResponse:
    """Return one run's status, or the most recent run when no ID is supplied."""
    repository = FinancialDataRepository(session)
    run = repository.get_run(run_id) if run_id else repository.get_latest_run()
    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No pipeline run was found.",
        )
    return _run_status_response(run)


@router.get(
    "/quality/report",
    response_model=QualityReportResponse,
    tags=["quality"],
)
def quality_report(
    session: Annotated[Session, Depends(get_session)],
    run_id: str | None = Query(default=None),
) -> QualityReportResponse:
    """Return the latest persisted quality report and its rejected-row details."""
    repository = FinancialDataRepository(session)
    report = repository.get_quality_report(run_id)
    if report is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No quality report was found.",
        )
    rejected = repository.list_rejected_records(report.run_id)
    return QualityReportResponse(
        run_id=report.run_id,
        started_at=report.started_at,
        completed_at=report.completed_at,
        total_records=report.total_records,
        valid_records=report.valid_records,
        rejected_records=report.rejected_records,
        duplicate_count=report.duplicate_count,
        failures_by_reason=report.failures_by_reason,
        rejected_details=[
            RejectedRecordResponse(
                source_row=row.source_row,
                raw_record=row.raw_record,
                reasons=row.reasons,
            )
            for row in rejected
        ],
    )


@router.get(
    "/market-data",
    response_model=MarketDataPageResponse,
    tags=["market data"],
)
def market_data(
    session: Annotated[Session, Depends(get_session)],
    symbol: str | None = Query(default=None, min_length=1, max_length=10),
    limit: int = Query(default=100, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
) -> MarketDataPageResponse:
    """List validated records in date-descending order with bounded pagination."""
    records = FinancialDataRepository(session).list_market_data(
        symbol=symbol,
        limit=limit,
        offset=offset,
    )
    return MarketDataPageResponse(
        records=[
            MarketDataResponse(
                symbol=row.symbol,
                trade_date=row.trade_date,
                open=float(row.open),
                high=float(row.high),
                low=float(row.low),
                close=float(row.close),
                volume=row.volume,
            )
            for row in records
        ],
        limit=limit,
        offset=offset,
    )


def _run_status_response(run: IngestionRun) -> PipelineStatusResponse:
    return PipelineStatusResponse(
        run_id=run.run_id,
        source_name=run.source_name,
        status=run.status,
        started_at=run.started_at,
        completed_at=run.completed_at,
        total_records=run.total_records,
        valid_records=run.valid_records,
        rejected_records=run.rejected_records,
        error_message=run.error_message,
    )
