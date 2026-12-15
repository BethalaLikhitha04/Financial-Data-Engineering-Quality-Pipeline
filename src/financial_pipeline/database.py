"""SQLAlchemy engine, session, and schema helpers."""

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from financial_pipeline.models import Base


class DatabaseConfigurationError(ValueError):
    """Raised when database configuration is missing or invalid."""


def create_database_engine(database_url: str) -> Engine:
    """Create an engine for PostgreSQL or an isolated SQLite test database."""
    if not database_url or not database_url.strip():
        raise DatabaseConfigurationError("DATABASE_URL must be configured.")

    engine_options: dict[str, object] = {"pool_pre_ping": True}
    if database_url.startswith("sqlite"):
        engine_options["connect_args"] = {"check_same_thread": False}
        if database_url.endswith(":memory:") or database_url in {
            "sqlite://",
            "sqlite:///:memory:",
        }:
            engine_options["poolclass"] = StaticPool

    try:
        return create_engine(database_url, **engine_options)
    except Exception as exc:
        raise DatabaseConfigurationError(
            "Unable to create the database engine."
        ) from exc


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create sessions that remain usable after committing a transaction."""
    return sessionmaker(bind=engine, expire_on_commit=False)


def create_schema(engine: Engine) -> None:
    """Create missing tables and indexes for the configured database."""
    Base.metadata.create_all(engine)
