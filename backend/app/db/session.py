from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None
_worker_engine: Engine | None = None
_worker_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    """Return the lazily initialized SQLAlchemy engine bound to the app role."""
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = create_engine(
            settings.require_database_app_url(),
            pool_pre_ping=True,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            future=True,
        )
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Return the lazily initialized sessionmaker for the app engine."""
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(),
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
    return _session_factory


def SessionLocal() -> Session:  # noqa: N802
    """Create a new SQLAlchemy Session bound to the current app engine."""
    return get_session_factory()()


def reset_engine() -> None:
    """Dispose the cached app engine and clear the sessionmaker (for tests)."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


def get_worker_engine() -> Engine:
    """Return the lazily initialized SQLAlchemy engine bound to the worker role."""
    global _worker_engine
    if _worker_engine is None:
        settings = get_settings()
        _worker_engine = create_engine(
            settings.require_database_worker_url(),
            pool_pre_ping=True,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            future=True,
        )
    return _worker_engine


def get_worker_session_factory() -> sessionmaker[Session]:
    """Return the lazily initialized sessionmaker for the worker engine."""
    global _worker_session_factory
    if _worker_session_factory is None:
        _worker_session_factory = sessionmaker(
            bind=get_worker_engine(),
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
    return _worker_session_factory


def WorkerSessionLocal() -> Session:  # noqa: N802
    """Create a new SQLAlchemy Session bound to the current worker engine."""
    return get_worker_session_factory()()


def reset_worker_engine() -> None:
    """Dispose the cached worker engine and clear its sessionmaker (for tests)."""
    global _worker_engine, _worker_session_factory
    if _worker_engine is not None:
        _worker_engine.dispose()
    _worker_engine = None
    _worker_session_factory = None


def get_db() -> Iterator[Session]:
    """FastAPI dependency yielding a DB session and always closing it."""
    session = SessionLocal()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def apply_scope(session: Session, identity_id: UUID, workspace_id: UUID) -> None:
    """Apply transaction-local RLS scope settings for the active transaction.

    Uses PostgreSQL `set_config(..., is_local=true)` so scope never leaks
    across pooled connections after commit or rollback.
    """
    uid = str(UUID(str(identity_id)))
    wid = str(UUID(str(workspace_id)))
    session.execute(text("SELECT set_config('app.identity_id', :uid, true)"), {"uid": uid})
    session.execute(text("SELECT set_config('app.workspace_id', :wid, true)"), {"wid": wid})


@contextmanager
def scoped_transaction(
    session: Session,
    identity_id: UUID,
    workspace_id: UUID,
) -> Iterator[Session]:
    """Run work in a transaction with transaction-local RLS scope applied.

    If no transaction is active on `session`, starts and commits/rolls back
    the outer transaction. If a transaction is already active, wraps the work
    in a SAVEPOINT (`begin_nested()`) so the caller remains responsible for
    committing or rolling back the outer transaction.
    """
    if session.in_transaction():
        with session.begin_nested():
            apply_scope(session, identity_id, workspace_id)
            yield session
    else:
        with session.begin():
            apply_scope(session, identity_id, workspace_id)
            yield session
