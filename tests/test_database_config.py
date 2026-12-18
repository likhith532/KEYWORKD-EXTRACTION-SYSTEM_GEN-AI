"""Optional database configuration tests; no live PostgreSQL is required."""
import pytest
from sqlalchemy.engine import make_url

from persistence.database import database_url, get_engine, clear_engine_cache


@pytest.fixture(autouse=True)
def clear_database_engine():
    clear_engine_cache()
    yield
    clear_engine_cache()


def test_database_is_optional_when_environment_variable_is_missing(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert database_url() is None
    with pytest.raises(RuntimeError, match="not configured"):
        get_engine()


def test_postgres_urls_select_psycopg_three_and_require_tls(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgres://user:secret@host/db")
    url = database_url()
    assert url == "postgresql+psycopg://user:secret@host/db"
    parsed = make_url(url)
    assert parsed.get_backend_name() == "postgresql"
    assert parsed.get_driver_name() == "psycopg"
    engine = get_engine()
    assert engine.url.drivername == "postgresql+psycopg"
    assert engine.pool.size() == 1
    assert engine.pool._max_overflow == 0


def test_explicit_neon_ssl_query_is_preserved(monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql://user:secret@host/db?sslmode=verify-full",
    )
    parsed = make_url(database_url())
    assert parsed.query["sslmode"] == "verify-full"


def test_non_postgres_database_urls_are_rejected(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///local.db")
    with pytest.raises(RuntimeError, match="PostgreSQL"):
        database_url()
