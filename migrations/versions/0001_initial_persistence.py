"""Initial persistent document and analysis schema."""
from alembic import op

from persistence.models import Base

revision = "0001_initial_persistence"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # Use the shared SQLAlchemy metadata so the migration and ORM stay aligned.
    Base.metadata.create_all(bind=op.get_bind())


def downgrade():
    # This migration is intended for a new, dedicated application database.
    # Drop in dependency order; never run against a database with unrelated data.
    Base.metadata.drop_all(bind=op.get_bind())
