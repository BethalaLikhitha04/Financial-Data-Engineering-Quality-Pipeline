"""FastAPI application factory and OpenAPI application entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from financial_pipeline.api.routes import router
from financial_pipeline.config import Settings, get_settings
from financial_pipeline.database import (
    create_database_engine,
    create_schema,
    create_session_factory,
)
from financial_pipeline.logging_config import configure_logging

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    engine: Engine | None = None,
) -> FastAPI:
    """Create the API app with configured services or injected test resources."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings)

    resolved_engine = engine
    if resolved_engine is None and resolved_settings.database_url:
        resolved_engine = create_database_engine(resolved_settings.database_url)
    if resolved_engine is not None:
        create_schema(resolved_engine)

    session_factory: sessionmaker[Session] | None = (
        create_session_factory(resolved_engine) if resolved_engine is not None else None
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        if resolved_engine is not None:
            resolved_engine.dispose()

    app = FastAPI(
        title=resolved_settings.app_name,
        version="0.1.0",
        description=(
            "Financial market-data ingestion, validation, and pipeline reporting."
        ),
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.engine = resolved_engine
    app.state.session_factory = session_factory
    app.include_router(router)

    @app.exception_handler(SQLAlchemyError)
    async def handle_database_error(_, exc: SQLAlchemyError) -> JSONResponse:
        logger.exception("Database request failed")
        return JSONResponse(
            status_code=503,
            content={"detail": "Database operation failed."},
        )

    return app


app = create_app()
