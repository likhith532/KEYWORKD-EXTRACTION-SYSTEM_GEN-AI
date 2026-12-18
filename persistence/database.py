"""Lazy, optional SQLAlchemy database access.

If DATABASE_URL is absent or the database is unavailable, importing the Flask
application and using the original extraction endpoints remains unaffected.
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
    # Render/Neon may provide the legacy postgres:// scheme.
    if value.startswith("postgres://"):
        value = "postgresql://" + value[len("postgres://"):]
    return value


@lru_cache(maxsize=1)
def get_engine():
    url = database_url()
    if not url:
        raise RuntimeError("DATABASE_URL is not configured.")
    parsed = make_url(url)
    if parsed.get_backend_name() != "postgresql":
        raise RuntimeError("DATABASE_URL must point to PostgreSQL.")
    return create_engine(
        url,
        pool_pre_ping=True,
        pool_recycle=300,
        pool_size=1,
        max_overflow=0,
        connect_args={"connect_timeout": 5},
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
    """Return True only when a configured PostgreSQL database responds."""
    try:
        with get_engine().connect() as connection:
            connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


def clear_engine_cache():
    """Test helper; dispose cached connections before clearing configuration."""
    if get_engine.cache_info().currsize:
        get_engine().dispose()
    get_session_factory.cache_clear()
    get_engine.cache_clear()
