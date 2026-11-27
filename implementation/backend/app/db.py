"""Database engine, session factory and transaction helper (research.md R1, R6).

PostgreSQL only, READ COMMITTED isolation. Services open explicit transactions with
``transaction(session)``; row locking is done with ``app.core.locking.lock_row``.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(
        get_settings().DATABASE_URL,
        pool_pre_ping=True,
        isolation_level="READ COMMITTED",
        future=True,
    )


@lru_cache
def get_sessionmaker() -> sessionmaker[Session]:
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


def get_session() -> Iterator[Session]:
    """FastAPI dependency yielding one session per request."""
    session = get_sessionmaker()()
    try:
        yield session
    finally:
        session.close()


@contextmanager
def transaction(session: Session) -> Iterator[Session]:
    """Commit on success, roll back on any exception (all-or-nothing state changes)."""
    try:
        yield session
        session.commit()
    except BaseException:
        session.rollback()
        raise
