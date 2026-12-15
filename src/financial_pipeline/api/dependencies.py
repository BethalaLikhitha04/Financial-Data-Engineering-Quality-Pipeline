"""Reusable FastAPI dependencies."""

from collections.abc import Iterator

from fastapi import HTTPException, Request, status
from sqlalchemy.orm import Session


def get_session(request: Request) -> Iterator[Session]:
    """Provide one database session for a request or report configuration errors."""
    factory = request.app.state.session_factory
    if factory is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is not configured.",
        )

    with factory() as session:
        yield session
