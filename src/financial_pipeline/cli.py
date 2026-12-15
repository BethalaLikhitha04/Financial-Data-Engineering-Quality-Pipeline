"""Command-line entry point for running the configured financial-data pipeline."""

import json
import logging

from financial_pipeline.config import get_settings
from financial_pipeline.database import (
    create_database_engine,
    create_schema,
    create_session_factory,
)
from financial_pipeline.ingestion import CsvDataProvider
from financial_pipeline.logging_config import configure_logging
from financial_pipeline.pipeline import (
    FinancialDataPipeline,
    PipelineExecutionError,
)

logger = logging.getLogger(__name__)


def main() -> int:
    """Run the configured CSV pipeline and return a process exit code."""
    settings = get_settings()
    configure_logging(settings)
    if not settings.database_url:
        logger.error("DATABASE_URL must be configured before running the pipeline.")
        return 2

    engine = None
    try:
        engine = create_database_engine(settings.database_url)
        create_schema(engine)
        result = FinancialDataPipeline(
            CsvDataProvider(settings=settings),
            create_session_factory(engine),
        ).run()
    except PipelineExecutionError as exc:
        logger.error(
            "Pipeline run %s failed during %s (status recorded: %s).",
            exc.run_id,
            exc.stage,
            exc.status_recorded,
        )
        return 1
    except Exception:
        logger.exception("Unable to run the financial-data pipeline.")
        return 1
    finally:
        if engine is not None:
            engine.dispose()

    print(
        json.dumps(
            {
                "run_id": result.run_id,
                "status": result.status,
                "source_name": result.source_name,
                "started_at": result.started_at.isoformat(),
                "completed_at": result.completed_at.isoformat(),
                **result.report.as_dict(),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
