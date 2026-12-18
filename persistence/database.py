"""Lazy, optional SQLAlchemy database access.

The Flask extraction application does not initialize this module at import time.
A missing or unavailable DATABASE_URL therefore never blocks basic extraction.
"""
import os
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker


def database_url():
    value = os.getenv("DATABASE_URL", "").strip()
    if not value:
        return None
    # Normalize provider legacy URLs and explicitly select installed psycopg 3.
    if value.startswith("postgres://"):
        value = "postgresql://" + value[len("postgres://"):]
    if value.startswith("postgresql://"):
        value = "postgresql+psycopg://" + value[len("postgresql://"):]
    if not value.startswith("postgresql+psycopg://"):
        raise RuntimeError("DATABASE_URL must use a PostgreSQL connection URL.")
    return value


@lru_cache(maxsize=1)
def get_engine():
    url = database_url()
    if not url:
        raise RuntimeError("DATABASE_URL is not configured.")
    parsed = make_url(url)
    if parsed.get_backend_name() != "postgresql" or parsed.get_driver_name() != "psycopg":
        raise RuntimeError("DATABASE_URL must use PostgreSQL with psycopg 3.")
    connect_args = {"connect_timeout": 5}
    # Neon connection strings normally include sslmode=require. Enforce TLS
    # when callers provide a bare URL, without overriding explicit query args.
    if "sslmode" not in parsed.query:
        connect_args["sslmode"] = "require"
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=1,
        max_overflow=0,
        pool_timeout=5,
        connect_args=connect_args,
    )


@lru_cache(maxsize=1)
def get_session_factory():
    return sessionmaker(bind=get_engine(), autoflush=False, expire_on_commit=False)


@contextmanager
def session_scope():
    """Yield a transactional SQLAlchemy session and always close it."""
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_database_connection():
    """Return True only when configured PostgreSQL responds to SELECT 1."""
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def clear_engine_cache():
    """Dispose cached connections before tests change environment settings."""
    if get_engine.cache_info().currsize:
        get_engine().dispose()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
