# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Indian Institute of Technology Bombay
"""Database engine and sessions (SQLAlchemy 2). PostgreSQL in production, SQLite for development and tests."""
from __future__ import annotations

import datetime
import os
from typing import Iterator, Optional

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime.datetime:
    """Current UTC time without tzinfo: every timestamp in the database is naive UTC (same on SQLite and PostgreSQL)."""
    return datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)


_engine: Optional[Engine] = None
_factory: Optional[sessionmaker] = None


def make_engine(url: str) -> Engine:
    kwargs = {"pool_pre_ping": True, "future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        path = url.split("///", 1)[-1]
        if path and path != ":memory:" and not path.startswith(":"):
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    eng = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _fk_on(dbapi_conn, _rec):                     # enforce foreign keys on SQLite too
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()
    return eng


def configure(url: str) -> None:
    """(Re)bind the module to a database URL. Called once at start-up (and by tests)."""
    global _engine, _factory
    if _engine is not None:
        _engine.dispose()
    _engine = make_engine(url)
    _factory = sessionmaker(bind=_engine, expire_on_commit=False, future=True)


def engine() -> Engine:
    if _engine is None:
        from .config import get_settings
        configure(get_settings().database_url)
    return _engine


def session_factory() -> sessionmaker:
    engine()
    return _factory


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    s = session_factory()()
    try:
        yield s
    finally:
        s.close()


def create_all() -> None:
    """Create missing tables (development and tests; production uses Alembic migrations)."""
    from . import models  # noqa: F401  (registers the tables)
    Base.metadata.create_all(engine())
