"""Pipeline orchestration with transactional persistence and explicit failures."""

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy.orm import Session, sessionmaker

from financial_pipeline.ingestion import DataProvider, IngestionService
from financial_pipeline.models import IngestionRun
from financial_pipeline.quality import DataQualityValidator, QualityReport
from financial_pipeline.repository import FinancialDataRepository
from financial_pipeline.transformation import transform_market_data

logger = logging.getLogger(__name__)


class PipelineExecutionError(RuntimeError):
    """Raised when a pipeline stage fails; includes the run's persisted identity."""

    def __init__(
        self,
        run_id: str,
        stage: str,
        status_recorded: bool,
        message: str,
    ) -> None:
        super().__init__(message)
        self.run_id = run_id
        self.stage = stage
        self.status_recorded = status_recorded


@dataclass(frozen=True)
class PipelineRunResult:
    """Summary returned after a pipeline run commits successfully."""

    run_id: str
    status: str
    source_name: str
    started_at: datetime
    completed_at: datetime
    report: QualityReport


class FinancialDataPipeline:
    """Run ingestion, cleaning, validation, and persistence as one workflow."""

    def __init__(
        self,
        provider: DataProvider,
        session_factory: sessionmaker[Session],
    ) -> None:
        self.provider = provider
        self.session_factory = session_factory

    def run(self) -> PipelineRunResult:
        """Execute all stages and persist either a full result or a failure status."""
        run_id = str(uuid4())
        started_at = datetime.now(timezone.utc)
        stage = "initialization"
        self._create_run(run_id, started_at)

        try:
            stage = "ingestion"
            ingestion_result = IngestionService(self.provider).ingest()

            stage = "transformation"
            transformed = transform_market_data(ingestion_result.raw_data)

            stage = "validation"
            validation = DataQualityValidator().validate(
                transformed,
                started_at=started_at,
            )

            stage = "persistence"
            completed_at = datetime.now(timezone.utc)
            status = (
                "completed_with_rejections"
                if validation.report.rejected_records
                else "completed"
            )
            with self.session_factory() as session, session.begin():
                repository = FinancialDataRepository(session)
                repository.upsert_market_data(
                    validation.valid_records.to_dict(orient="records")
                )
                repository.save_quality_report(
                    run_id,
                    validation.report,
                    validation.rejected_records.to_dict(orient="records"),
                )
                repository.mark_run_completed(
                    run_id,
                    completed_at,
                    validation.report,
                )

            logger.info(
                "Pipeline run %s completed with status %s",
                run_id,
                status,
            )
            return PipelineRunResult(
                run_id=run_id,
                status=status,
                source_name=ingestion_result.metadata.source_name,
                started_at=started_at,
                completed_at=completed_at,
                report=validation.report,
            )
        except Exception as exc:
            logger.exception("Pipeline run %s failed during %s", run_id, stage)
            status_recorded = self._mark_run_failed(run_id, stage, exc)
            raise PipelineExecutionError(
                run_id=run_id,
                stage=stage,
                status_recorded=status_recorded,
                message=f"Pipeline run failed during {stage}.",
            ) from exc

    def _create_run(self, run_id: str, started_at: datetime) -> None:
        try:
            with self.session_factory() as session, session.begin():
                FinancialDataRepository(session).add_run(
                    IngestionRun(
                        run_id=run_id,
                        source_name=self.provider.source_name,
                        status="running",
                        started_at=started_at,
                    )
                )
        except Exception as exc:
            logger.exception("Unable to create pipeline run record %s", run_id)
            raise PipelineExecutionError(
                run_id=run_id,
                stage="initialization",
                status_recorded=False,
                message="Unable to initialize the pipeline run.",
            ) from exc

    def _mark_run_failed(self, run_id: str, stage: str, error: Exception) -> bool:
        completed_at = datetime.now(timezone.utc)
        error_message = f"{stage}: {type(error).__name__}"
        try:
            with self.session_factory() as session, session.begin():
                FinancialDataRepository(session).mark_run_failed(
                    run_id,
                    completed_at,
                    error_message,
                )
        except Exception:
            logger.exception("Unable to persist failure status for run %s", run_id)
            return False
        return True
