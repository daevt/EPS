"""Database plumbing for the simulated providers."""

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from mock_providers.models import MockBase


def build_sessionmaker(url: str) -> sessionmaker[Session]:
    engine = create_engine(url, pool_pre_ping=True, future=True)
    MockBase.metadata.create_all(engine)
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db(request: Request) -> Iterator[Session]:
    session = request.app.state.sessionmaker()
    try:
        yield session
    finally:
        session.close()
