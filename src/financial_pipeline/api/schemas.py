"""Pydantic response models for the HTTP API."""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class HealthResponse(BaseModel):
    status: Literal["ok", "unhealthy"]
    database: Literal["connected", "not_configured", "unavailable"]


class PipelineRunResponse(BaseModel):
    run_id: str
    status: str
    source_name: str
    started_at: datetime
    completed_at: datetime
    total_records: int
    valid_records: int
    rejected_records: int
    duplicate_count: int
    failures_by_reason: dict[str, int]


class PipelineStatusResponse(BaseModel):
    run_id: str
    source_name: str
    status: str
    started_at: datetime
    completed_at: datetime | None
    total_records: int
    valid_records: int
    rejected_records: int
    error_message: str | None


class RejectedRecordResponse(BaseModel):
    source_row: int
    raw_record: dict[str, Any]
    reasons: list[str]


class QualityReportResponse(BaseModel):
    run_id: str
    started_at: datetime
    completed_at: datetime
    total_records: int
    valid_records: int
    rejected_records: int
    duplicate_count: int
    failures_by_reason: dict[str, int]
    rejected_details: list[RejectedRecordResponse]


class MarketDataResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    symbol: str
    trade_date: date
    open: float
    high: float
    low: float
    close: float
    volume: int


class MarketDataPageResponse(BaseModel):
    records: list[MarketDataResponse]
    limit: int
    offset: int
