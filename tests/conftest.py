import pytest
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from financial_pipeline.database import (
    create_database_engine,
    create_schema,
    create_session_factory,
)


@pytest.fixture
def database_engine(tmp_path) -> Engine:
    engine = create_database_engine(f"sqlite:///{tmp_path / 'test.db'}")
    create_schema(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def session_factory(database_engine: Engine) -> sessionmaker:
    return create_session_factory(database_engine)
