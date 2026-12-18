"""Exercise the Alembic revision itself against an isolated SQLite test DB."""
import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect


MIGRATION_PATH = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0001_initial_persistence.py"
SPEC = importlib.util.spec_from_file_location("initial_persistence_migration", MIGRATION_PATH)
MIGRATION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MIGRATION)


def test_initial_migration_upgrade_and_downgrade():
    engine = create_engine("sqlite+pysqlite:///:memory:")
    with engine.begin() as connection:
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            MIGRATION.upgrade()
        assert set(inspect(connection).get_table_names()) == {
            "alembic_version", "documents", "analyses", "keywords",
            "collections", "collection_documents", "intelligence_results",
        }
        with Operations.context(context):
            MIGRATION.downgrade()
        assert inspect(connection).get_table_names() == ["alembic_version"]
    engine.dispose()
